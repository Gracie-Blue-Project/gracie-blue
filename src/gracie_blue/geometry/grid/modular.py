from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from gracie_blue.geometry.grid.base import _resolve_clip_bounds
from gracie_blue.models.assets import Point
from gracie_blue.models.layers import FloatingBlock, GridSpec, RectBounds


@dataclass(frozen=True)
class ModularSnapGuide:
    """Visual magnetic snap guide line (vertical or horizontal) in quilt inches."""

    orientation: Literal["v", "h"]
    pos_in: float


@dataclass
class ModularGrid:
    """Open quilt design wall holding individually sized blocks with magnetic seam snapping."""

    origin_x_in: float = 0.0
    origin_y_in: float = 0.0
    width_in: float = 48.0
    height_in: float = 48.0
    snap_blocks_together: bool = True
    snap_increment_in: float = 1.0

    @classmethod
    def from_spec(
        cls,
        spec: GridSpec,
        *,
        canvas_bounds: RectBounds | None = None,
    ) -> ModularGrid:
        clip = _resolve_clip_bounds(spec, canvas_bounds)
        if clip is not None and clip.width > 0 and clip.height > 0:
            return cls(
                origin_x_in=clip.x,
                origin_y_in=clip.y,
                width_in=clip.width,
                height_in=clip.height,
                snap_blocks_together=spec.snap_blocks_together,
                snap_increment_in=spec.snap_increment_in,
            )
        return cls(
            origin_x_in=spec.origin_x_in,
            origin_y_in=spec.origin_y_in,
            width_in=spec.cols * spec.cell_width_in,
            height_in=spec.rows * spec.cell_height_in,
            snap_blocks_together=spec.snap_blocks_together,
            snap_increment_in=spec.snap_increment_in,
        )

    def bounds_in(self) -> RectBounds:
        return RectBounds(
            x=self.origin_x_in,
            y=self.origin_y_in,
            width=self.width_in,
            height=self.height_in,
        )

    def cell_polygon(self, cell_key: str) -> list[Point]:
        raise KeyError(f"ModularGrid uses modular_blocks instead of fixed cell {cell_key!r}.")

    def cell_at_point(self, x: float, y: float) -> str | None:
        return None

    def all_cell_keys(self) -> list[str]:
        return []


def snap_modular_block_size(
    width_in: float,
    height_in: float,
    *,
    snap_enabled: bool = True,
    snap_increment_in: float = 1.0,
    min_size_in: float = 1.0,
) -> tuple[float, float]:
    """Snap a modular block's finished width and height to clean inch increments when enabled."""
    if not snap_enabled or snap_increment_in <= 0:
        return (max(min_size_in, round(width_in, 3)), max(min_size_in, round(height_in, 3)))
    inc = float(snap_increment_in)
    sw = max(min_size_in, round(round(width_in / inc) * inc, 3))
    sh = max(min_size_in, round(round(height_in / inc) * inc, 3))
    return (sw, sh)


def snap_modular_block_position(
    center_x_in: float,
    center_y_in: float,
    width_in: float,
    height_in: float,
    existing_blocks: Sequence[FloatingBlock],
    *,
    bounds: RectBounds | None = None,
    snap_enabled: bool = True,
    snap_increment_in: float = 1.0,
    tolerance_in: float = 0.85,
    ignore_block_id: str | None = None,
) -> tuple[float, float, list[ModularSnapGuide]]:
    """Snap a modular block's center so its edges align seam-flush with neighbors or grid.

    When ``snap_enabled`` is False, returns the exact raw coordinates with no snap guides.
    """
    if not snap_enabled:
        return (center_x_in, center_y_in, [])

    hw = width_in / 2.0
    hh = height_in / 2.0
    left = center_x_in - hw
    right = center_x_in + hw
    top = center_y_in - hh
    bottom = center_y_in + hh

    x_targets: list[float] = []
    y_targets: list[float] = []

    if bounds is not None and bounds.width > 0 and bounds.height > 0:
        x_targets.extend(
            [bounds.x, bounds.x + bounds.width / 2.0, bounds.x + bounds.width]
        )
        y_targets.extend(
            [bounds.y, bounds.y + bounds.height / 2.0, bounds.y + bounds.height]
        )

    for other in existing_blocks:
        if ignore_block_id is not None and other.id == ignore_block_id:
            continue
        ow, oh = other.footprint_size_in()
        ohw = ow / 2.0
        ohh = oh / 2.0
        x_targets.extend([other.x_in - ohw, other.x_in, other.x_in + ohw])
        y_targets.extend([other.y_in - ohh, other.y_in, other.y_in + ohh])

    # Find closest vertical (X) edge/center snap within tolerance
    best_dx: float | None = None
    best_x_guide: float | None = None
    for edge_val in (left, center_x_in, right):
        for target in x_targets:
            delta = target - edge_val
            if abs(delta) <= tolerance_in:
                if best_dx is None or abs(delta) < abs(best_dx):
                    best_dx = delta
                    best_x_guide = target

    # Find closest horizontal (Y) edge/center snap within tolerance
    best_dy: float | None = None
    best_y_guide: float | None = None
    for edge_val in (top, center_y_in, bottom):
        for target in y_targets:
            delta = target - edge_val
            if abs(delta) <= tolerance_in:
                if best_dy is None or abs(delta) < abs(best_dy):
                    best_dy = delta
                    best_y_guide = target

    guides: list[ModularSnapGuide] = []
    inc = max(0.25, float(snap_increment_in))
    origin_x = bounds.x if bounds is not None else 0.0
    origin_y = bounds.y if bounds is not None else 0.0

    if best_dx is not None and best_x_guide is not None:
        snapped_cx = center_x_in + best_dx
        guides.append(ModularSnapGuide("v", best_x_guide))
    else:
        # Snap left edge cleanly onto the increment grid
        snapped_left = origin_x + round((left - origin_x) / inc) * inc
        snapped_cx = snapped_left + hw

    if best_dy is not None and best_y_guide is not None:
        snapped_cy = center_y_in + best_dy
        guides.append(ModularSnapGuide("h", best_y_guide))
    else:
        snapped_top = origin_y + round((top - origin_y) / inc) * inc
        snapped_cy = snapped_top + hh

    return (round(snapped_cx, 4), round(snapped_cy, 4), guides)
