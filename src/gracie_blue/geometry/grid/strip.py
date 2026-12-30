from __future__ import annotations

import math
from dataclasses import dataclass, field

from gracie_blue.geometry.grid.base import _point_in_bounds, _rect_to_polygon, _resolve_clip_bounds
from gracie_blue.models.assets import Point
from gracie_blue.models.layers import GridSpec, RectBounds, StripStyle

_DEFAULT_BARGELLO_COL_WIDTHS: tuple[float, ...] = (
    1.0,
    1.5,
    2.0,
    2.5,
    3.0,
    2.5,
    2.0,
    1.5,
)
_DEFAULT_VARIABLE_WIDTHS: tuple[float, ...] = (1.0, 2.0, 3.0, 2.0)
_DEFAULT_VARIABLE_LENGTHS: tuple[float, ...] = (6.0, 10.0, 8.0)


@dataclass(frozen=True)
class _StripCellRecord:
    key: str
    bounds: RectBounds
    band_index: int
    seg_index: int
    finished_width_in: float
    finished_length_in: float


@dataclass(frozen=True)
class StripGrid:
    """Strip-pieced quilt grid supporting Jelly Roll, Brick, Bargello, Rail Fence & Variable."""

    cols: int
    rows: int
    strip_style: StripStyle = "jelly_roll"
    strip_width_in: float = 2.0
    strip_segment_length_in: float = 10.0
    origin_x_in: float = 0.0
    origin_y_in: float = 0.0
    clip_width_in: float | None = None
    clip_height_in: float | None = None
    orientation: str = "horizontal"
    strip_variable_widths_in: tuple[float, ...] = ()
    strip_variable_lengths_in: tuple[float, ...] = ()
    strip_stagger_ratio: float = 0.5
    strip_bargello_amplitude: int = 3
    strip_rail_count: int = 3
    strip_symmetry_mode: str = "none"

    _records: dict[str, _StripCellRecord] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _order: tuple[str, ...] = field(
        default_factory=tuple, init=False, repr=False, compare=False
    )
    _bounds: RectBounds = field(
        default_factory=RectBounds, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if self.cols < 1 or self.rows < 1:
            raise ValueError("StripGrid cols and rows must be >= 1.")
        if self.strip_width_in <= 0:
            raise ValueError("StripGrid strip_width_in must be positive.")
        bounds, records, order = self._build_layout()
        object.__setattr__(self, "_bounds", bounds)
        object.__setattr__(self, "_records", records)
        object.__setattr__(self, "_order", order)

    @classmethod
    def from_spec(
        cls,
        spec: GridSpec,
        *,
        canvas_bounds: RectBounds | None = None,
    ) -> StripGrid:
        if spec.grid_type != "strip":
            raise ValueError(f"Expected grid_type='strip', got {spec.grid_type!r}.")
        bounds = _resolve_clip_bounds(spec, canvas_bounds=canvas_bounds)
        orient = "vertical" if spec.orientation == "vertical" else "horizontal"
        return cls(
            cols=spec.cols,
            rows=spec.rows,
            strip_style=spec.strip_style,
            strip_width_in=spec.strip_width_in,
            strip_segment_length_in=spec.strip_segment_length_in,
            origin_x_in=bounds.x,
            origin_y_in=bounds.y,
            clip_width_in=bounds.width,
            clip_height_in=bounds.height,
            orientation=orient,
            strip_variable_widths_in=tuple(spec.strip_variable_widths_in),
            strip_variable_lengths_in=tuple(spec.strip_variable_lengths_in),
            strip_stagger_ratio=spec.strip_stagger_ratio,
            strip_bargello_amplitude=spec.strip_bargello_amplitude,
            strip_rail_count=spec.strip_rail_count,
            strip_symmetry_mode=spec.strip_symmetry_mode,
        )

    def _effective_bounds(self) -> RectBounds:
        if self.clip_width_in is not None and self.clip_height_in is not None:
            w = max(1.0, float(self.clip_width_in))
            h = max(1.0, float(self.clip_height_in))
        elif self.strip_style == "rail_fence":
            block_side = max(1.0, self.strip_rail_count * self.strip_width_in)
            w = max(1.0, self.cols * block_side)
            h = max(1.0, self.rows * block_side)
        else:
            seg = self.strip_segment_length_in if self.strip_segment_length_in > 0 else 12.0
            span_u = max(1.0, self.cols * seg)
            span_v = max(1.0, self.rows * self.strip_width_in)
            w, h = (span_v, span_u) if self.orientation == "vertical" else (span_u, span_v)
        return RectBounds(x=self.origin_x_in, y=self.origin_y_in, width=w, height=h)

    @staticmethod
    def _mirrored_sequence(seq: list[float]) -> list[float]:
        if len(seq) <= 1:
            return list(seq)
        return list(seq) + list(reversed(seq))

    def _to_world_rect(
        self,
        bounds: RectBounds,
        u0: float,
        v0: float,
        u1: float,
        v1: float,
    ) -> RectBounds | None:
        if self.orientation == "vertical":
            rx0, ry0, rx1, ry1 = bounds.x + v0, bounds.y + u0, bounds.x + v1, bounds.y + u1
        else:
            rx0, ry0, rx1, ry1 = bounds.x + u0, bounds.y + v0, bounds.x + u1, bounds.y + v1

        cx0 = max(bounds.x, rx0)
        cy0 = max(bounds.y, ry0)
        cx1 = min(bounds.x + bounds.width, rx1)
        cy1 = min(bounds.y + bounds.height, ry1)
        rw = cx1 - cx0
        rh = cy1 - cy0
        if rw <= 1e-4 or rh <= 1e-4:
            return None
        return RectBounds(x=cx0, y=cy0, width=rw, height=rh)

    def _build_layout(
        self,
    ) -> tuple[RectBounds, dict[str, _StripCellRecord], tuple[str, ...]]:
        bounds = self._effective_bounds()
        records: dict[str, _StripCellRecord] = {}
        order: list[str] = []
        is_vert = self.orientation == "vertical"
        span_u = bounds.height if is_vert else bounds.width
        span_v = bounds.width if is_vert else bounds.height

        def _add(
            key: str,
            rect: RectBounds | None,
            band_idx: int,
            seg_idx: int,
            fin_w: float,
            fin_l: float,
        ) -> None:
            if rect is None:
                return
            records[key] = _StripCellRecord(
                key=key,
                bounds=rect,
                band_index=band_idx,
                seg_index=seg_idx,
                finished_width_in=fin_w,
                finished_length_in=fin_l,
            )
            order.append(key)

        if self.strip_style == "rail_fence":
            rc = max(2, int(self.strip_rail_count))
            rail_w = max(0.25, float(self.strip_width_in))
            block_side = rc * rail_w
            n_bx = max(1, math.ceil(bounds.width / block_side - 1e-6))
            n_by = max(1, math.ceil(bounds.height / block_side - 1e-6))
            for br in range(n_by):
                for bc in range(n_bx):
                    bx0 = bc * block_side
                    by0 = br * block_side
                    horiz_rails = ((bc + br) % 2) == 0
                    for r_idx in range(rc):
                        if horiz_rails:
                            rx0, rx1 = bounds.x + bx0, bounds.x + bx0 + block_side
                            ry0, ry1 = (
                                bounds.y + by0 + r_idx * rail_w,
                                bounds.y + by0 + (r_idx + 1) * rail_w,
                            )
                        else:
                            rx0, rx1 = (
                                bounds.x + bx0 + r_idx * rail_w,
                                bounds.x + bx0 + (r_idx + 1) * rail_w,
                            )
                            ry0, ry1 = bounds.y + by0, bounds.y + by0 + block_side
                        cx0 = max(bounds.x, rx0)
                        cy0 = max(bounds.y, ry0)
                        cx1 = min(bounds.x + bounds.width, rx1)
                        cy1 = min(bounds.y + bounds.height, ry1)
                        cw, ch = cx1 - cx0, cy1 - cy0
                        if cw > 1e-4 and ch > 1e-4:
                            key = f"{bc},{br}:{r_idx}"
                            fin_w = ch if self.orientation != "vertical" else cw
                            fin_l = cw if self.orientation != "vertical" else ch
                            _add(
                                key,
                                RectBounds(x=cx0, y=cy0, width=cw, height=ch),
                                r_idx,
                                bc + br,
                                fin_w,
                                fin_l,
                            )
            return bounds, records, tuple(order)

        if self.strip_style == "bargello":
            col_widths = list(self.strip_variable_widths_in) or list(_DEFAULT_BARGELLO_COL_WIDTHS)
            if self.strip_symmetry_mode in ("mirror_h", "mirror_4way"):
                col_widths = self._mirrored_sequence(col_widths)
            band_h = max(0.25, float(self.strip_width_in))
            amp = max(1, int(self.strip_bargello_amplitude))
            period = max(4, amp * 2)
            num_bands = max(1, math.ceil(span_v / band_h - 1e-6))

            u_cur = 0.0
            col_idx = 0
            while u_cur < span_u - 1e-6:
                cw = max(0.25, col_widths[col_idx % len(col_widths)])
                u_next = min(span_u, u_cur + cw)
                if (
                    self.strip_symmetry_mode in ("mirror_h", "mirror_4way")
                    and u_cur >= span_u * 0.5
                ):
                    phase_col = max(0, round((span_u - u_next) / max(0.5, cw)))
                else:
                    phase_col = col_idx
                # Triangle-sine smooth wave shift
                half_p = period * 0.5
                t_pos = phase_col % period
                wave = (t_pos / half_p) if t_pos <= half_p else (period - t_pos) / half_p
                shift = round(wave * amp)

                for b_idx in range(num_bands):
                    v0 = b_idx * band_h
                    v1 = min(span_v, (b_idx + 1) * band_h)
                    rect = self._to_world_rect(bounds, u_cur, v0, u_next, v1)
                    if rect is not None:
                        actual_u = u_next - u_cur
                        actual_v = v1 - v0
                        logical_band = (b_idx - shift) % max(4, num_bands)
                        if self.strip_symmetry_mode in ("mirror_v", "mirror_4way"):
                            logical_band = min(b_idx, max(0, (num_bands - 1) - b_idx)) - shift
                        _add(
                            f"{col_idx},{b_idx}",
                            rect,
                            logical_band,
                            col_idx,
                            actual_v,
                            actual_u,
                        )
                u_cur = u_next
                col_idx += 1
            return bounds, records, tuple(order)

        # Jelly Roll, Brick, or Variable strips along primary axis u
        if self.strip_style == "variable":
            widths_cycle = list(self.strip_variable_widths_in) or list(_DEFAULT_VARIABLE_WIDTHS)
            lengths_cycle = list(self.strip_variable_lengths_in) or list(_DEFAULT_VARIABLE_LENGTHS)
        else:
            widths_cycle = [max(0.25, float(self.strip_width_in))]
            if self.strip_variable_lengths_in:
                lengths_cycle = list(self.strip_variable_lengths_in)
            elif self.strip_segment_length_in > 0:
                lengths_cycle = [float(self.strip_segment_length_in)]
            else:
                lengths_cycle = [span_u]

        if self.strip_symmetry_mode in ("mirror_v", "mirror_4way") and len(widths_cycle) > 1:
            widths_cycle = self._mirrored_sequence(widths_cycle)
        if self.strip_symmetry_mode in ("mirror_h", "mirror_4way") and len(lengths_cycle) > 1:
            lengths_cycle = self._mirrored_sequence(lengths_cycle)

        v_cur = 0.0
        band_idx = 0
        while v_cur < span_v - 1e-6:
            bw = max(0.25, widths_cycle[band_idx % len(widths_cycle)])
            v_next = min(span_v, v_cur + bw)
            first_len = max(0.5, lengths_cycle[0])
            stagger = 0.0
            if (
                self.strip_style in ("brick", "variable")
                and band_idx % 2 == 1
                and first_len < span_u - 1e-4
            ):
                stagger = self.strip_stagger_ratio * first_len

            u_cur = -stagger
            seg_idx = 0
            while u_cur < span_u - 1e-6:
                seg_len = max(0.5, lengths_cycle[seg_idx % len(lengths_cycle)])
                u_end = u_cur + seg_len
                c_u0 = max(0.0, u_cur)
                c_u1 = min(span_u, u_end)
                rect = self._to_world_rect(bounds, c_u0, v_cur, c_u1, v_next)
                if rect is not None:
                    actual_u = c_u1 - c_u0
                    actual_v = v_next - v_cur
                    logical_band = (
                        min(band_idx, max(0, round(span_v / max(0.25, bw)) - 1 - band_idx))
                        if self.strip_symmetry_mode in ("mirror_v", "mirror_4way")
                        else band_idx
                    )
                    _add(
                        f"{band_idx},{seg_idx}",
                        rect,
                        logical_band,
                        seg_idx,
                        actual_v,
                        actual_u,
                    )
                u_cur = u_end
                seg_idx += 1
            v_cur = v_next
            band_idx += 1

        return bounds, records, tuple(order)

    def bounds_in(self) -> RectBounds:
        return self._bounds

    def clip_polygon(self) -> list[Point] | None:
        return _rect_to_polygon(self._bounds)

    def unclipped_cell_polygon(self, cell_key: str) -> list[Point]:
        return self.cell_polygon(cell_key)

    def cell_polygon(self, cell_key: str) -> list[Point]:
        rec = self._records.get(cell_key)
        if rec is None:
            raise KeyError(f"Unknown strip cell key: {cell_key!r}.")
        return _rect_to_polygon(rec.bounds)

    def cell_at_point(self, x: float, y: float) -> str | None:
        if not _point_in_bounds(x, y, self._bounds):
            return None
        for key in self._order:
            if _point_in_bounds(x, y, self._records[key].bounds):
                return key
        return None

    def all_cell_keys(self) -> list[str]:
        return list(self._order)

    def cell_band_index(self, cell_key: str) -> tuple[int, int]:
        """Return ``(band_index, segment_index)`` for deterministic strip/Bargello coloring."""
        rec = self._records.get(cell_key)
        if rec is None:
            return (0, 0)
        return (rec.band_index, rec.seg_index)

    def cell_dimensions_in(self, cell_key: str) -> tuple[float, float]:
        """Return ``(finished_strip_width_in, finished_length_in)`` in quilt inches."""
        rec = self._records.get(cell_key)
        if rec is None:
            return (self.strip_width_in, self.strip_segment_length_in or self.strip_width_in)
        return (rec.finished_width_in, rec.finished_length_in)

    def symmetric_cell_keys(self, cell_key: str, symmetry_mode: str = "none") -> list[str]:
        """Return mirrored/matching strip cell keys for interactive strip painting."""
        if cell_key not in self._records or symmetry_mode in ("none", "wave_repeat"):
            return [cell_key] if cell_key in self._records else []
        b = self._records[cell_key].bounds
        cx = b.x + b.width * 0.5
        cy = b.y + b.height * 0.5
        mx = 2.0 * self._bounds.x + self._bounds.width - cx
        my = 2.0 * self._bounds.y + self._bounds.height - cy
        pts: list[tuple[float, float]] = [(cx, cy)]
        if symmetry_mode in ("mirror_h", "mirror_4way"):
            pts.append((mx, cy))
        if symmetry_mode in ("mirror_v", "mirror_4way"):
            pts.append((cx, my))
        if symmetry_mode == "mirror_4way":
            pts.append((mx, my))
        keys: list[str] = []
        for px, py in pts:
            hit = self.cell_at_point(px, py)
            if hit is not None and hit not in keys:
                keys.append(hit)
        return keys or [cell_key]
