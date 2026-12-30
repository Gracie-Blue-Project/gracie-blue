from __future__ import annotations

import copy
import math
from dataclasses import dataclass

from gracie_blue.geometry.block_builder.primitives import (
    EPS,
    Segment,
    SubUnitKind,
    SymmetryMode,
    _clamp01,
    _clip_segment_to_boundary,
    _dist,
    _is_boundary_segment,
    _point_key,
    _point_to_segment_distance,
    _rotate_norm_aspect,
    apply_symmetry_to_curve,
    apply_symmetry_to_point,
    apply_symmetry_to_segment,
    extract_planar_faces,
    point_in_polygon,
    polygon_interior_point,
    polygon_signed_area,
    subunit_segments,
)
from gracie_blue.models import Block, Patch, Point, block_boundary_polygon


@dataclass
class _DesignerSnapshot:
    segments: list[Segment]
    patches: list[Patch]
    segment_groups: dict[tuple[tuple[int, int], tuple[int, int]], int]
    grid_cols: int = 4
    grid_rows: int = 4
    geometry_family: str = "square"


def _seg_key(a: Point, b: Point) -> tuple[tuple[int, int], tuple[int, int]]:
    ka, kb = _point_key(a), _point_key(b)
    return (ka, kb) if ka <= kb else (kb, ka)


class BlockDesignerState:
    """Stateful planar block designer with polygon shapes, symmetry, curves, and undo/redo."""

    def __init__(
        self,
        *,
        grid_cols: int = 4,
        grid_rows: int = 4,
        symmetry: SymmetryMode = SymmetryMode.NONE,
        geometry_family: str = "square",
    ) -> None:
        self.grid_cols = max(1, grid_cols)
        self.grid_rows = max(1, grid_rows)
        self.symmetry = symmetry
        self.geometry_family: str = geometry_family
        self.segments: list[Segment] = []
        self._segment_groups: dict[tuple[tuple[int, int], tuple[int, int]], int] = {}
        self._next_group_id: int = 1
        self.patches: list[Patch] = [
            Patch(
                patch_index=0,
                points=block_boundary_polygon(geometry_family),
                color_slot=1,
            )
        ]
        self._undo_stack: list[_DesignerSnapshot] = []
        self._redo_stack: list[_DesignerSnapshot] = []

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def _capture_snapshot(self) -> _DesignerSnapshot:
        return _DesignerSnapshot(
            segments=list(self.segments),
            patches=copy.deepcopy(self.patches),
            segment_groups=dict(self._segment_groups),
            grid_cols=self.grid_cols,
            grid_rows=self.grid_rows,
            geometry_family=self.geometry_family,
        )

    def _push_undo(self) -> None:
        self._undo_stack.append(self._capture_snapshot())
        self._redo_stack.clear()

    def push_manual_undo_snapshot(self, snapshot: _DesignerSnapshot) -> None:
        """Push a previously captured snapshot (for multi-cell paint strokes)."""
        self._undo_stack.append(snapshot)
        self._redo_stack.clear()

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        self._redo_stack.append(self._capture_snapshot())
        snap = self._undo_stack.pop()
        self.segments = snap.segments
        self.patches = snap.patches
        self._segment_groups = dict(snap.segment_groups)
        self.grid_cols = max(1, snap.grid_cols)
        self.grid_rows = max(1, snap.grid_rows)
        self.geometry_family = snap.geometry_family
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        self._undo_stack.append(self._capture_snapshot())
        snap = self._redo_stack.pop()
        self.segments = snap.segments
        self.patches = snap.patches
        self._segment_groups = dict(snap.segment_groups)
        self.grid_cols = max(1, snap.grid_cols)
        self.grid_rows = max(1, snap.grid_rows)
        self.geometry_family = snap.geometry_family
        return True

    def set_geometry_family(self, geometry_family: str) -> None:
        """Switch block boundary shape (square, hex, triangle, diamond) with Undo support."""
        fam = (
            geometry_family
            if geometry_family in ("square", "hex", "triangle", "diamond")
            else "square"
        )
        if fam == self.geometry_family:
            return
        self._push_undo()
        self.geometry_family = fam
        self.segments = []
        self._segment_groups = {}
        self.patches = [
            Patch(
                patch_index=0,
                points=block_boundary_polygon(fam),
                color_slot=1,
            )
        ]
        if fam != "square":
            self.grid_cols = 2
            self.grid_rows = 2
            if fam == "hex":
                self.symmetry = SymmetryMode.ROTATE_6
            elif fam == "triangle":
                self.symmetry = SymmetryMode.TRI_6
            elif fam == "diamond":
                self.symmetry = SymmetryMode.MIRROR_4
        elif self.symmetry in (
            SymmetryMode.ROTATE_3,
            SymmetryMode.TRI_6,
            SymmetryMode.ROTATE_6,
            SymmetryMode.HEX_12,
        ):
            self.symmetry = SymmetryMode.NONE

    def set_grid_dimensions(self, cols: int, rows: int) -> None:
        """Set independent snap grid columns & rows, keeping symmetry aspect-safe."""
        new_cols = max(1, int(cols))
        new_rows = max(1, int(rows))
        self.grid_cols = new_cols
        self.grid_rows = new_rows
        if self.geometry_family == "square" and new_cols != new_rows and self.symmetry in (
            SymmetryMode.ROTATE_4,
            SymmetryMode.OCTAGONAL_8,
        ):
            self.symmetry = SymmetryMode.MIRROR_4

    def clear(self) -> None:
        if not self.segments and len(self.patches) == 1 and self.patches[0].color_slot == 1:
            return
        self._push_undo()
        self.segments = []
        self._segment_groups = {}
        self.patches = [
            Patch(
                patch_index=0,
                points=block_boundary_polygon(self.geometry_family),
                color_slot=1,
            )
        ]

    def _rebuild_patches_preserving_slots(self) -> None:
        old_patches = self.patches
        faces = extract_planar_faces(self.segments, geometry_family=self.geometry_family)
        if not faces:
            faces = [block_boundary_polygon(self.geometry_family)]

        new_patches: list[Patch] = []
        for idx, poly in enumerate(faces):
            sample = polygon_interior_point(poly)
            inherited_slot = 1
            for old_patch in old_patches:
                if point_in_polygon(sample, old_patch.points):
                    inherited_slot = old_patch.color_slot
                    break
            new_patches.append(
                Patch(
                    patch_index=idx,
                    points=poly,
                    color_slot=inherited_slot,
                    shape_type="polygon",
                )
            )
        self.patches = new_patches

    def _add_segments_internal(
        self,
        new_segments: list[Segment],
        *,
        group_as_stroke: bool = False,
    ) -> bool:
        existing_keys = {_seg_key(a, b) for a, b in self.segments}
        to_add: list[Segment] = []
        for seg_a, seg_b in new_segments:
            clipped = _clip_segment_to_boundary(seg_a, seg_b, self.geometry_family)
            if clipped is None or _is_boundary_segment(
                clipped[0], clipped[1], self.geometry_family
            ):
                continue
            key = _seg_key(clipped[0], clipped[1])
            if key not in existing_keys:
                existing_keys.add(key)
                to_add.append(clipped)

        if not to_add:
            return False

        self._push_undo()
        self.segments.extend(to_add)
        if group_as_stroke:
            gid = self._next_group_id
            self._next_group_id += 1
            for a, b in to_add:
                self._segment_groups[_seg_key(a, b)] = gid
        self._rebuild_patches_preserving_slots()
        return True

    def add_seam(self, p1: Point, p2: Point) -> bool:
        """Draw a seam line (replicated under current symmetry) and update planar patches."""
        if _dist(p1, p2) <= EPS:
            return False
        sym_segs = apply_symmetry_to_segment(
            p1, p2, self.symmetry, geometry_family=self.geometry_family
        )
        return self._add_segments_internal(sym_segs)

    def add_curve_seam(
        self,
        p0: Point,
        ctrl: Point,
        p1: Point,
        *,
        steps: int = 12,
    ) -> bool:
        """Draw a smooth quadratic Bezier curve seam (honoring symmetry) and update patches."""
        if _dist(p0, p1) <= EPS:
            return False
        sym_segs = apply_symmetry_to_curve(
            p0, ctrl, p1, self.symmetry, steps=steps, geometry_family=self.geometry_family
        )
        return self._add_segments_internal(sym_segs, group_as_stroke=True)

    def segments_to_erase_near(
        self,
        point: Point,
        *,
        tolerance: float = 0.035,
    ) -> list[Segment]:
        """Return all seam segments that would be erased by clicking near point."""
        if not self.segments:
            return []

        best_idx: int | None = None
        best_dist = tolerance
        for idx, (a, b) in enumerate(self.segments):
            d = _point_to_segment_distance(point, a, b)
            if d <= best_dist:
                best_dist = d
                best_idx = idx

        if best_idx is None:
            return []

        target_a, target_b = self.segments[best_idx]
        target_key = _seg_key(target_a, target_b)
        group_id = self._segment_groups.get(target_key)
        remove_keys: set[tuple[tuple[int, int], tuple[int, int]]] = set()

        if group_id is not None:
            for a, b in self.segments:
                k = _seg_key(a, b)
                if self._segment_groups.get(k) == group_id:
                    remove_keys.add(k)
        else:
            sym_targets = apply_symmetry_to_segment(
                target_a, target_b, self.symmetry, geometry_family=self.geometry_family
            )
            for a, b in sym_targets:
                remove_keys.add(_seg_key(a, b))

        return [(a, b) for a, b in self.segments if _seg_key(a, b) in remove_keys]

    def erase_seam_near(self, point: Point, *, tolerance: float = 0.035) -> bool:
        """Erase the closest seam or whole curve stroke within tolerance."""
        to_erase = self.segments_to_erase_near(point, tolerance=tolerance)
        if not to_erase:
            return False
        remove_keys = {_seg_key(a, b) for a, b in to_erase}
        remaining = [(a, b) for a, b in self.segments if _seg_key(a, b) not in remove_keys]
        if len(remaining) == len(self.segments):
            return False

        self._push_undo()
        self.segments = remaining
        for k in remove_keys:
            self._segment_groups.pop(k, None)
        self._rebuild_patches_preserving_slots()
        return True

    def preview_subunit_segments(
        self,
        col: int,
        row: int,
        kind: SubUnitKind,
        *,
        rotation_deg: int = 0,
    ) -> list[Segment]:
        """Return symmetric preview segments for stamping a sub-unit without mutating state."""
        if not (0 <= col < self.grid_cols and 0 <= row < self.grid_rows):
            return []
        base_segs = subunit_segments(
            col,
            row,
            self.grid_cols,
            self.grid_rows,
            kind,
            rotation_deg=rotation_deg,
        )
        all_segs: list[Segment] = []
        seen: set[tuple[tuple[int, int], tuple[int, int]]] = set()
        for a, b in base_segs:
            for sa, sb in apply_symmetry_to_segment(
                a, b, self.symmetry, geometry_family=self.geometry_family
            ):
                k = _seg_key(sa, sb)
                if k not in seen:
                    seen.add(k)
                    all_segs.append((sa, sb))
        return all_segs

    def stamp_subunit(
        self,
        col: int,
        row: int,
        kind: SubUnitKind,
        *,
        rotation_deg: int = 0,
    ) -> bool:
        """Stamp a quilting sub-unit into sub-cell (col, row), honoring symmetry."""
        all_segs = self.preview_subunit_segments(col, row, kind, rotation_deg=rotation_deg)
        if not all_segs:
            return False
        is_curved = kind in (
            SubUnitKind.DRUNKARDS_PATH,
            SubUnitKind.ORANGE_PEEL,
            SubUnitKind.ARCH,
            SubUnitKind.CIRCLE,
        )
        return self._add_segments_internal(all_segs, group_as_stroke=is_curved)

    def rotate_block_90(self, *, ccw: bool = False) -> None:
        """Rotate the block by its native symmetry step (90° sq, 60° hex, 120° tri, 180° dia)."""
        self._push_undo()

        if self.geometry_family == "hex":
            deg = -60.0 if ccw else 60.0
            aspect = math.sqrt(3.0) / 2.0

            def _rot(pt: Point) -> Point:
                rp = _rotate_norm_aspect(pt, deg, aspect=aspect, center=(0.5, 0.5))
                return (_clamp01(rp[0]), _clamp01(rp[1]))
        elif self.geometry_family == "triangle":
            deg = -120.0 if ccw else 120.0
            aspect = 2.0 / math.sqrt(3.0)

            def _rot(pt: Point) -> Point:
                rp = _rotate_norm_aspect(pt, deg, aspect=aspect, center=(0.5, 2.0 / 3.0))
                return (_clamp01(rp[0]), _clamp01(rp[1]))
        elif self.geometry_family == "diamond":

            def _rot(pt: Point) -> Point:
                return (_clamp01(1.0 - pt[0]), _clamp01(1.0 - pt[1]))
        else:

            def _rot(pt: Point) -> Point:
                x, y = pt
                return (
                    (_clamp01(y), _clamp01(1.0 - x))
                    if ccw
                    else (_clamp01(1.0 - y), _clamp01(x))
                )

        new_groups: dict[tuple[tuple[int, int], tuple[int, int]], int] = {}
        new_segs: list[Segment] = []
        for a, b in self.segments:
            ra, rb = _rot(a), _rot(b)
            old_gid = self._segment_groups.get(_seg_key(a, b))
            new_segs.append((ra, rb))
            if old_gid is not None:
                new_groups[_seg_key(ra, rb)] = old_gid
        self.segments = new_segs
        self._segment_groups = new_groups
        for patch in self.patches:
            patch.points = [_rot(pt) for pt in patch.points]
        if self.geometry_family == "square":
            self.grid_cols, self.grid_rows = self.grid_rows, self.grid_cols

    def flip_block(self, *, vertical: bool = False) -> None:
        """Mirror the entire block design horizontally or vertically."""
        self._push_undo()

        def _flip(pt: Point) -> Point:
            x, y = pt
            if vertical:
                return (_clamp01(x), _clamp01(1.0 - y))
            return (_clamp01(1.0 - x), _clamp01(y))

        new_groups: dict[tuple[tuple[int, int], tuple[int, int]], int] = {}
        new_segs: list[Segment] = []
        for a, b in self.segments:
            fa, fb = _flip(a), _flip(b)
            old_gid = self._segment_groups.get(_seg_key(a, b))
            new_segs.append((fa, fb))
            if old_gid is not None:
                new_groups[_seg_key(fa, fb)] = old_gid
        self.segments = new_segs
        self._segment_groups = new_groups
        for patch in self.patches:
            pts = [_flip(pt) for pt in patch.points]
            if polygon_signed_area(pts) < 0:
                pts.reverse()
            patch.points = pts

    def patch_index_at(self, point: Point) -> int | None:
        for patch in self.patches:
            if point_in_polygon(point, patch.points):
                return patch.patch_index
        return None

    def paint_patch_slot(
        self,
        patch_index: int,
        color_slot: int,
        *,
        use_symmetry: bool = True,
        record_undo: bool = True,
    ) -> bool:
        """Assign color_slot to a patch (and its symmetric counterparts when enabled)."""
        if color_slot < 1:
            raise ValueError("color_slot must be >= 1.")
        target = next((p for p in self.patches if p.patch_index == patch_index), None)
        if target is None:
            return False

        indices_to_paint: set[int] = {patch_index}
        if use_symmetry and self.symmetry != SymmetryMode.NONE:
            sample = polygon_interior_point(target.points)
            for sym_pt in apply_symmetry_to_point(
                sample, self.symmetry, geometry_family=self.geometry_family
            ):
                sym_idx = self.patch_index_at(sym_pt)
                if sym_idx is not None:
                    indices_to_paint.add(sym_idx)

        changed = any(
            p.color_slot != color_slot
            for p in self.patches
            if p.patch_index in indices_to_paint
        )
        if not changed:
            return False

        if record_undo:
            self._push_undo()
        for patch in self.patches:
            if patch.patch_index in indices_to_paint:
                patch.color_slot = color_slot
        return True

    def remap_color_slots(self, remap: dict[int, int]) -> bool:
        """Undoably remap patch color slots using ``{old_slot: new_slot}``."""
        if not remap:
            return False
        changed = any(
            p.color_slot in remap and max(1, int(remap[p.color_slot])) != p.color_slot
            for p in self.patches
        )
        if not changed:
            return False
        self._push_undo()
        for patch in self.patches:
            if patch.color_slot in remap:
                patch.color_slot = max(1, int(remap[patch.color_slot]))
        return True

    def load_from_block(self, block: Block, *, push_undo: bool = False) -> None:
        """Load an existing Block into the designer for editing, templating, or duplication."""
        if push_undo:
            self._push_undo()
        else:
            self._undo_stack.clear()
            self._redo_stack.clear()

        self.geometry_family = block.geometry_family
        self.grid_cols = max(1, block.grid_cols)
        self.grid_rows = max(1, block.grid_rows)
        self._segment_groups = {}

        extracted: list[Segment] = []
        seen: set[tuple[tuple[int, int], tuple[int, int]]] = set()
        for patch in block.patches:
            pts = patch.points
            n = len(pts)
            for i in range(n):
                a, b = pts[i], pts[(i + 1) % n]
                clipped = _clip_segment_to_boundary(a, b, self.geometry_family)
                if clipped is None or _is_boundary_segment(
                    clipped[0], clipped[1], self.geometry_family
                ):
                    continue
                key = _seg_key(clipped[0], clipped[1])
                if key not in seen:
                    seen.add(key)
                    extracted.append(clipped)

        self.segments = extracted
        self.patches = copy.deepcopy(block.patches)

    def to_block(
        self,
        name: str,
        *,
        geometry_family: str | None = None,
        source_library_id: int | None = None,
    ) -> Block:
        fam = geometry_family if geometry_family is not None else self.geometry_family
        return Block(
            name=name.strip(),
            patches=[
                Patch(
                    patch_index=idx,
                    points=list(patch.points),
                    color_slot=patch.color_slot,
                    shape_type=patch.shape_type,
                )
                for idx, patch in enumerate(self.patches)
            ],
            geometry_family=fam,
            grid_cols=self.grid_cols,
            grid_rows=self.grid_rows,
            is_builtin=False,
            source_library_id=source_library_id,
        )
