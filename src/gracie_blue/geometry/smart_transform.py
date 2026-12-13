from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from gracie_blue.models.assets import Point

_CARDINAL_ROTATION_SNAPS: tuple[float, ...] = (
    0.0,
    45.0,
    90.0,
    135.0,
    180.0,
    225.0,
    270.0,
    315.0,
    360.0,
)


@dataclass(frozen=True)
class SmartScaleResult:
    """Result of smart interactive scaling from a corner or edge handle."""

    x_in: float
    y_in: float
    width_in: float
    height_in: float
    guides: list[tuple[str, float]] = field(default_factory=list)
    below_min_size: bool = False


def snap_rotation_angle(
    raw_deg: float,
    *,
    shift_held: bool,
    snap_enabled: bool = True,
) -> float:
    """Snap rotation to 15° when Shift is held, or magnetically near cardinal/45° angles."""
    norm = float(raw_deg) % 360.0
    if shift_held:
        return (round(norm / 15.0) * 15.0) % 360.0
    if snap_enabled:
        for target in _CARDINAL_ROTATION_SNAPS:
            if abs(norm - target) <= 2.5:
                return target % 360.0
    return norm


def _snap_increment(val: float, inc: float) -> float:
    step = max(0.125, float(inc))
    return round(val / step) * step


def smart_scale_rect(
    *,
    handle: str,
    pointer_in: Point,
    orig_x: float,
    orig_y: float,
    orig_w: float,
    orig_h: float,
    rotation_deg: float = 0.0,
    preserve_aspect: bool = True,
    from_center: bool = False,
    aspect_ratio: float | None = None,
    snap_enabled: bool = True,
    snap_increment_in: float = 0.5,
    snap_x_targets: Sequence[float] = (),
    snap_y_targets: Sequence[float] = (),
    suggested_size_in: tuple[float, float] | None = None,
    min_size_in: float | None = None,
    min_clamp_in: float = 1.0,
    max_clamp_in: float = 120.0,
) -> SmartScaleResult:
    """Compute new center & size when dragging a corner or edge handle with smart snapping."""
    rad = math.radians(rotation_deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)

    # Transform pointer into the original rectangle's local coordinate frame
    dx_w = pointer_in[0] - orig_x
    dy_w = pointer_in[1] - orig_y
    local_px = dx_w * cos_a + dy_w * sin_a
    local_py = -dx_w * sin_a + dy_w * cos_a

    hx_sign = (
        -1 if handle in ("tl", "bl", "left") else (1 if handle in ("tr", "br", "right") else 0)
    )
    hy_sign = (
        -1 if handle in ("tl", "tr", "top") else (1 if handle in ("bl", "br", "bottom") else 0)
    )

    ratio = (
        max(1e-4, float(aspect_ratio))
        if aspect_ratio is not None and aspect_ratio > 1e-4
        else max(1e-4, orig_w / max(1e-4, orig_h))
    )

    if from_center:
        raw_w = abs(local_px) * 2.0 if hx_sign != 0 else orig_w
        raw_h = abs(local_py) * 2.0 if hy_sign != 0 else orig_h
    else:
        anchor_lx = -hx_sign * (orig_w * 0.5) if hx_sign != 0 else 0.0
        anchor_ly = -hy_sign * (orig_h * 0.5) if hy_sign != 0 else 0.0
        raw_w = hx_sign * (local_px - anchor_lx) if hx_sign != 0 else orig_w
        raw_h = hy_sign * (local_py - anchor_ly) if hy_sign != 0 else orig_h

    new_w = max(min_clamp_in, min(max_clamp_in, raw_w))
    new_h = max(min_clamp_in, min(max_clamp_in, raw_h))

    if preserve_aspect:
        if hx_sign != 0 and hy_sign != 0:
            scale_x = new_w / max(1e-4, orig_w)
            scale_y = new_h / max(1e-4, orig_h)
            if abs(scale_x - 1.0) >= abs(scale_y - 1.0):
                new_h = max(min_clamp_in, min(max_clamp_in, new_w / ratio))
                new_w = max(min_clamp_in, min(max_clamp_in, new_h * ratio))
            else:
                new_w = max(min_clamp_in, min(max_clamp_in, new_h * ratio))
                new_h = max(min_clamp_in, min(max_clamp_in, new_w / ratio))
        elif hx_sign != 0:
            new_h = max(min_clamp_in, min(max_clamp_in, new_w / ratio))
            new_w = max(min_clamp_in, min(max_clamp_in, new_h * ratio))
        elif hy_sign != 0:
            new_w = max(min_clamp_in, min(max_clamp_in, new_h * ratio))
            new_h = max(min_clamp_in, min(max_clamp_in, new_w / ratio))

    guides: list[tuple[str, float]] = []
    if snap_enabled:
        snapped_to_suggested = False
        if suggested_size_in is not None:
            sw, sh = suggested_size_in
            tol_s = 0.35
            if (hx_sign != 0 and abs(new_w - sw) <= tol_s) or (
                hy_sign != 0 and abs(new_h - sh) <= tol_s
            ):
                if preserve_aspect or (hx_sign != 0 and hy_sign != 0):
                    new_w, new_h = sw, sh
                    snapped_to_suggested = True
                elif hx_sign != 0 and abs(new_w - sw) <= tol_s:
                    new_w = sw
                    snapped_to_suggested = True
                elif hy_sign != 0 and abs(new_h - sh) <= tol_s:
                    new_h = sh
                    snapped_to_suggested = True

        axis_aligned = abs(rotation_deg % 90.0) <= 1.0
        snapped_x_edge = False
        snapped_y_edge = False
        if not snapped_to_suggested and axis_aligned:
            tol_edge = 0.4
            rot_quarters = round((rotation_deg % 360.0) / 90.0) % 4
            # Map local handle motion onto world X / Y edges only when unrotated (0°);
            # rotated 90/180/270 still benefits cleanly for simple rectangular alignment:
            if rot_quarters == 0:
                if hx_sign != 0:
                    anchor_wx = orig_x if from_center else (orig_x - hx_sign * orig_w * 0.5)
                    moving_wx = anchor_wx + hx_sign * (new_w * 0.5 if from_center else new_w)
                    best_dx: float | None = None
                    best_tx: float | None = None
                    for tx in snap_x_targets:
                        diff = tx - moving_wx
                        if abs(diff) <= tol_edge and (best_dx is None or abs(diff) < abs(best_dx)):
                            best_dx = diff
                            best_tx = tx
                    if best_dx is not None and best_tx is not None:
                        scale_mul = 2.0 if from_center else 1.0
                        cand_w = (moving_wx + best_dx - anchor_wx) * hx_sign * scale_mul
                        if min_clamp_in <= cand_w <= max_clamp_in:
                            new_w = cand_w
                            snapped_x_edge = True
                            guides.append(("v", best_tx))
                            if preserve_aspect:
                                new_h = max(min_clamp_in, min(max_clamp_in, new_w / ratio))
                if hy_sign != 0 and not (preserve_aspect and snapped_x_edge):
                    anchor_wy = orig_y if from_center else (orig_y - hy_sign * orig_h * 0.5)
                    moving_wy = anchor_wy + hy_sign * (new_h * 0.5 if from_center else new_h)
                    best_dy: float | None = None
                    best_ty: float | None = None
                    for ty in snap_y_targets:
                        diff = ty - moving_wy
                        if abs(diff) <= tol_edge and (best_dy is None or abs(diff) < abs(best_dy)):
                            best_dy = diff
                            best_ty = ty
                    if best_dy is not None and best_ty is not None:
                        scale_mul = 2.0 if from_center else 1.0
                        cand_h = (moving_wy + best_dy - anchor_wy) * hy_sign * scale_mul
                        if min_clamp_in <= cand_h <= max_clamp_in:
                            new_h = cand_h
                            snapped_y_edge = True
                            guides.append(("h", best_ty))
                            if preserve_aspect:
                                new_w = max(min_clamp_in, min(max_clamp_in, new_h * ratio))

        if not snapped_to_suggested and not snapped_x_edge and not snapped_y_edge:
            x_dominant = (
                hy_sign == 0
                or not preserve_aspect
                or abs(new_w - orig_w) >= abs(new_h - orig_h)
            )
            if hx_sign != 0 and x_dominant:
                snapped_w = _snap_increment(new_w, snap_increment_in)
                new_w = max(min_clamp_in, min(max_clamp_in, snapped_w))
                if preserve_aspect:
                    new_h = max(min_clamp_in, min(max_clamp_in, new_w / ratio))
            elif hy_sign != 0:
                snapped_h = _snap_increment(new_h, snap_increment_in)
                new_h = max(min_clamp_in, min(max_clamp_in, snapped_h))
                if preserve_aspect:
                    new_w = max(min_clamp_in, min(max_clamp_in, new_h * ratio))
            if not preserve_aspect and hx_sign != 0 and hy_sign != 0:
                snapped_h = _snap_increment(new_h, snap_increment_in)
                new_h = max(min_clamp_in, min(max_clamp_in, snapped_h))

    if from_center:
        shift_lx = 0.0
        shift_ly = 0.0
    else:
        shift_lx = hx_sign * (new_w - orig_w) * 0.5 if hx_sign != 0 else 0.0
        shift_ly = hy_sign * (new_h - orig_h) * 0.5 if hy_sign != 0 else 0.0

    new_x = orig_x + shift_lx * cos_a - shift_ly * sin_a
    new_y = orig_y + shift_lx * sin_a + shift_ly * cos_a
    below_min = bool(min_size_in is not None and min(new_w, new_h) < float(min_size_in) - 1e-4)

    return SmartScaleResult(
        x_in=round(new_x, 4),
        y_in=round(new_y, 4),
        width_in=round(new_w, 4),
        height_in=round(new_h, 4),
        guides=guides,
        below_min_size=below_min,
    )
