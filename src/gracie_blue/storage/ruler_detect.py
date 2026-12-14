from __future__ import annotations

import cmath
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from PIL import Image, ImageOps

RulerEdge = Literal["top", "bottom", "left", "right"]
RulerUnit = Literal["in", "cm"]

_CANDIDATE_K: tuple[int, ...] = (1, 2, 4, 5, 8, 10, 16)


@dataclass(frozen=True)
class DetectedRuler:
    """Result of automatic ruler detection and fabric-only crop computation."""

    edge: RulerEdge
    ruler_box_norm: tuple[float, float, float, float]
    fabric_crop_norm: tuple[float, float, float, float]
    px_per_major_unit: float
    unit: RulerUnit
    px_per_in: float
    crop_width_in: float
    crop_height_in: float
    subdivisions: int
    confidence: float
    tick_positions_px: tuple[float, ...]
    summary: str


def _fft(vals: list[complex], *, invert: bool = False) -> list[complex]:
    """Iterative radix-2 Cooley-Tukey FFT on a power-of-2 length list."""
    n = len(vals)
    a = list(vals)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            a[i], a[j] = a[j], a[i]

    length = 2
    sign = 1.0 if invert else -1.0
    while length <= n:
        half = length >> 1
        ang = sign * 2.0 * math.pi / length
        wlen = cmath.rect(1.0, ang)
        for i in range(0, n, length):
            w = 1.0 + 0j
            for k in range(half):
                u = a[i + k]
                v = a[i + k + half] * w
                a[i + k] = u + v
                a[i + k + half] = u - v
                w *= wlen
        length <<= 1

    if invert:
        inv_n = 1.0 / n
        return [x * inv_n for x in a]
    return a


def _autocorr_fft(signal: Sequence[float], max_lag: int) -> list[float]:
    """Compute unbiased normalized autocorrelation for lags ``0..max_lag`` via FFT."""
    n = len(signal)
    if n < 4 or max_lag < 1:
        return [0.0] * (max(0, max_lag) + 1)
    mean = sum(signal) / n
    centered = [x - mean for x in signal]
    energy = sum(x * x for x in centered)
    if energy <= 1e-9:
        return [0.0] * (max_lag + 1)

    fft_n = 1
    target = 2 * n
    while fft_n < target:
        fft_n <<= 1

    padded: list[complex] = [complex(x, 0.0) for x in centered] + [0j] * (fft_n - n)
    spec = _fft(padded, invert=False)
    power = [complex(c.real * c.real + c.imag * c.imag, 0.0) for c in spec]
    raw_ac = _fft(power, invert=True)

    r0 = raw_ac[0].real
    if r0 <= 1e-9:
        return [0.0] * (max_lag + 1)

    limit = min(max_lag, n - 2)
    out = [0.0] * (max_lag + 1)
    out[0] = 1.0
    for lag in range(1, limit + 1):
        norm = r0 * (1.0 - lag / n)
        if norm > 1e-9:
            out[lag] = max(-1.0, min(1.0, raw_ac[lag].real / norm))
        else:
            out[lag] = 0.0
    return out


def _moving_average(vals: Sequence[float], win: int) -> list[float]:
    n = len(vals)
    if n == 0:
        return []
    half = max(1, win // 2)
    pref = [0.0] * (n + 1)
    for i, v in enumerate(vals):
        pref[i + 1] = pref[i] + v
    out = [0.0] * n
    for i in range(n):
        lo = max(0, i - half)
        hi = min(n, i + half + 1)
        out[i] = (pref[hi] - pref[lo]) / float(hi - lo)
    return out


def _band_tick_signals(
    rows_luma: list[list[float]],
    d0: int,
    d1: int,
    axis_len: int,
    win: int,
) -> tuple[list[float], list[float]]:
    count = max(1, d1 - d0)
    prof = [0.0] * axis_len
    for d in range(d0, d1):
        row = rows_luma[d]
        for t in range(axis_len):
            prof[t] += row[t]
    inv = 1.0 / count
    for t in range(axis_len):
        prof[t] *= inv
    smooth = _moving_average(prof, win)
    dark_sig = [max(0.0, smooth[t] - prof[t]) for t in range(axis_len)]
    light_sig = [max(0.0, prof[t] - smooth[t]) for t in range(axis_len)]
    return dark_sig, light_sig


def _harmonic_score(ac: Sequence[float], lag: int, max_lag: int) -> float:
    if lag < 2 or lag > max_lag:
        return 0.0
    vals = [ac[lag]]
    if lag * 2 <= max_lag:
        vals.append(ac[lag * 2])
    if lag * 3 <= max_lag:
        vals.append(ac[lag * 3])
    base = sum(vals) / len(vals)
    left_v = ac[max(1, round(lag * 0.72))]
    right_v = ac[min(max_lag, round(lag * 1.28))]
    valley = min(left_v, right_v)
    return base - 0.35 * max(0.0, valley)


def _refine_peak_lag(ac: Sequence[float], lag: int) -> float:
    if lag <= 1 or lag >= len(ac) - 1:
        return float(lag)
    y0, y1, y2 = ac[lag - 1], ac[lag], ac[lag + 1]
    denom = y0 - 2.0 * y1 + y2
    if abs(denom) < 1e-9:
        return float(lag)
    delta = 0.5 * (y0 - y2) / denom
    delta = max(-0.6, min(0.6, delta))
    return float(lag) + delta


def _fit_centered_square(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    img_w: int,
    img_h: int,
) -> tuple[float, float, float, float]:
    px_w = max(1.0, (x1 - x0) * img_w)
    px_h = max(1.0, (y1 - y0) * img_h)
    side = min(px_w, px_h)
    nw = max(0.05, min(1.0, side / max(1, img_w)))
    nh = max(0.05, min(1.0, side / max(1, img_h)))
    cx = (x0 + x1) * 0.5
    cy = (y0 + y1) * 0.5
    nx = max(x0, min(x1 - nw, cx - nw * 0.5))
    ny = max(y0, min(y1 - nh, cy - nh * 0.5))
    return (nx, ny, nw, nh)


def _best_tick_phase(sig: Sequence[float], period: float) -> tuple[float, tuple[float, ...]]:
    n = len(sig)
    if n < 4 or period < 2.0:
        return (0.0, ())
    steps = max(12, min(120, round(period * 2)))
    best_phi = 0.0
    best_score = -1.0
    for s in range(steps):
        phi = (s / steps) * period
        total = 0.0
        cnt = 0
        pos = phi
        while pos < n - 1:
            idx = round(pos)
            lo = max(0, idx - 1)
            hi = min(n, idx + 2)
            total += max(sig[lo:hi])
            cnt += 1
            pos += period
        if cnt >= 2:
            avg = total / cnt
            if avg > best_score:
                best_score = avg
                best_phi = phi

    ticks: list[float] = []
    pos = best_phi
    while pos < n - 0.5:
        ticks.append(pos)
        pos += period
    return best_phi, tuple(ticks)


def _extract_oriented_rows(
    luma_bytes: bytes,
    rgb_bytes: bytes,
    w: int,
    h: int,
    edge: RulerEdge,
    depths_to_read: list[int],
) -> tuple[dict[int, list[float]], dict[int, tuple[float, float, float]], int, int]:
    """Return oriented row luma and mean RGB for requested depths from ``edge`` inward."""
    axis_len = w if edge in ("top", "bottom") else h
    depth_len = h if edge in ("top", "bottom") else w
    rows_luma: dict[int, list[float]] = {}
    rows_rgb: dict[int, tuple[float, float, float]] = {}
    inv_axis = 1.0 / max(1, axis_len)

    for d in depths_to_read:
        if d < 0 or d >= depth_len:
            continue
        rl = [0.0] * axis_len
        sr = sg = sb = 0.0
        if edge == "top":
            row_off = d * w
            for t in range(axis_len):
                idx = row_off + t
                rl[t] = float(luma_bytes[idx])
                bidx = idx * 3
                sr += rgb_bytes[bidx]
                sg += rgb_bytes[bidx + 1]
                sb += rgb_bytes[bidx + 2]
        elif edge == "bottom":
            y = h - 1 - d
            row_off = y * w
            for t in range(axis_len):
                idx = row_off + t
                rl[t] = float(luma_bytes[idx])
                bidx = idx * 3
                sr += rgb_bytes[bidx]
                sg += rgb_bytes[bidx + 1]
                sb += rgb_bytes[bidx + 2]
        elif edge == "left":
            x = d
            for t in range(axis_len):
                idx = t * w + x
                rl[t] = float(luma_bytes[idx])
                bidx = idx * 3
                sr += rgb_bytes[bidx]
                sg += rgb_bytes[bidx + 1]
                sb += rgb_bytes[bidx + 2]
        else:  # right
            x = w - 1 - d
            for t in range(axis_len):
                idx = t * w + x
                rl[t] = float(luma_bytes[idx])
                bidx = idx * 3
                sr += rgb_bytes[bidx]
                sg += rgb_bytes[bidx + 1]
                sb += rgb_bytes[bidx + 2]
        rows_luma[d] = rl
        rows_rgb[d] = (sr * inv_axis, sg * inv_axis, sb * inv_axis)

    return rows_luma, rows_rgb, axis_len, depth_len


def _find_fundamental_lag(
    ac: Sequence[float],
    min_lag: int,
    max_lag: int,
    axis_len: int,
) -> tuple[int, float]:
    """Return ``(fundamental_lag, score)`` preferring the finest true tick spacing."""
    peaks: list[tuple[int, float]] = []
    max_peak_val = 0.0
    for lag in range(min_lag, max_lag + 1):
        val = ac[lag]
        if val < 0.28:
            continue
        if val < ac[lag - 1] or (lag + 1 <= max_lag and val < ac[lag + 1]):
            continue
        if axis_len / float(lag) < 2.4:
            continue
        left_v = ac[max(1, round(lag * 0.62))]
        right_v = ac[min(max_lag, round(lag * 1.38))]
        prom = val - min(left_v, right_v)
        if prom < 0.16:
            continue
        peaks.append((lag, val))
        if val > max_peak_val:
            max_peak_val = val

    if not peaks:
        return (0, 0.0)

    # Choose the smallest lag that achieves strong correlation and harmonic support
    threshold = max(0.32, max_peak_val * 0.52)
    for lag, val in peaks:
        if val >= threshold:
            h2 = ac[lag * 2] if lag * 2 <= max_lag else val
            if h2 >= 0.25 or val >= 0.45:
                return (lag, 0.6 * val + 0.4 * max(val, h2))

    best_lag, best_val = max(peaks, key=lambda p: p[1])
    return (best_lag, best_val)


def _detect_edge_candidate(
    luma_bytes: bytes,
    rgb_bytes: bytes,
    w: int,
    h: int,
    orig_w: int,
    orig_h: int,
    center_rgb: tuple[float, float, float],
    edge: RulerEdge,
    unit_override: Literal["auto", "in", "cm"],
    square_crop: bool,
) -> DetectedRuler | None:
    axis_len = w if edge in ("top", "bottom") else h
    depth_len = h if edge in ("top", "bottom") else w
    if axis_len < 60 or depth_len < 40:
        return None

    max_depth = max(14, min(depth_len - 12, int(depth_len * 0.36)))
    band_h = max(4, min(9, depth_len // 55))
    step_d = max(2, band_h // 2)
    win = max(7, axis_len // 34)
    min_lag = max(3, axis_len // 220)
    max_lag = min(axis_len // 2, int(axis_len * 0.42))
    if max_lag <= min_lag + 2:
        return None

    # Include edge scan rows plus dense interior window (avoids aliasing on dotted/patterned fabric)
    int_start = max(max_depth + 4, int(depth_len * 0.44))
    int_end = min(depth_len, int_start + max(42, band_h * 6))
    depths = list(range(0, max_depth + 1))
    depths.extend(range(int_start, int_end))
    rows_luma_map, rows_rgb_map, _, _ = _extract_oriented_rows(
        luma_bytes, rgb_bytes, w, h, edge, depths
    )
    rows_luma = [rows_luma_map.get(d, [0.0] * axis_len) for d in range(max_depth + 1)]

    # Precompute max interior autocorrelation per polarity & lag
    interior_max_ac: list[list[float]] = [
        [0.0] * (max_lag + 1),
        [0.0] * (max_lag + 1),
    ]
    for probe_d in range(int_start, max(int_start + 1, int_end - band_h + 1), max(2, band_h // 2)):
        probe_rows = [
            rows_luma_map[probe_d + k]
            for k in range(band_h)
            if (probe_d + k) in rows_luma_map
        ]
        if len(probe_rows) < 2:
            continue
        p_dark, p_light = _band_tick_signals(probe_rows, 0, len(probe_rows), axis_len, win)
        for pol, p_sig in ((0, p_dark), (1, p_light)):
            if max(p_sig) < 4.0:
                continue
            p_ac = _autocorr_fft(p_sig, max_lag)
            for ll in range(min_lag, max_lag + 1):
                if p_ac[ll] > interior_max_ac[pol][ll]:
                    interior_max_ac[pol][ll] = p_ac[ll]

    best_band_score = 0.0
    best_band_d = 0
    best_pol = 0  # 0 = dark ticks, 1 = light ticks
    best_lag = 0
    best_ac: list[float] = []
    # (d, dark_ac, light_ac, max_dark, max_light)
    band_records: list[tuple[int, list[float] | None, list[float] | None, float, float]] = []

    for d in range(0, max(1, max_depth - band_h + 1), step_d):
        dark_sig, light_sig = _band_tick_signals(rows_luma, d, d + band_h, axis_len, win)
        max_dark = max(dark_sig) if dark_sig else 0.0
        max_light = max(light_sig) if light_sig else 0.0
        dom_max = max(max_dark, max_light)

        band_rgbs = [rows_rgb_map[dd] for dd in range(d, d + band_h) if dd in rows_rgb_map]
        if band_rgbs:
            br = sum(c[0] for c in band_rgbs) / len(band_rgbs)
            bg = sum(c[1] for c in band_rgbs) / len(band_rgbs)
            bb = sum(c[2] for c in band_rgbs) / len(band_rgbs)
            band_color_sep = math.sqrt(
                (br - center_rgb[0]) ** 2
                + (bg - center_rgb[1]) ** 2
                + (bb - center_rgb[2]) ** 2
            )
        else:
            band_color_sep = 0.0

        band_acs: list[list[float] | None] = [None, None]
        for pol, sig, sig_max in ((0, dark_sig, max_dark), (1, light_sig, max_light)):
            if sig_max < 5.0 or sig_max < dom_max * 0.55:
                continue
            ac = _autocorr_fft(sig, max_lag)
            band_acs[pol] = ac
            local_lag, local_best = _find_fundamental_lag(ac, min_lag, max_lag, axis_len)
            if local_lag > 0:
                int_val = interior_max_ac[pol][local_lag]
                if int_val >= max(0.35, local_best * 0.60) and band_color_sep < 28.0:
                    continue
                if int_val >= max(0.78, local_best * 0.82):
                    continue
            if local_best > best_band_score and local_lag > 0:
                best_band_score = local_best
                best_band_d = d
                best_pol = pol
                best_lag = local_lag
                best_ac = ac
        band_records.append((d, band_acs[0], band_acs[1], max_dark, max_light))

    if best_band_score < 0.30 or best_lag <= 0:
        return None

    # Contiguous tick-active depth span around best_band_d with consistent period & polarity
    best_idx = next((i for i, row in enumerate(band_records) if row[0] == best_band_d), 0)

    def _band_matches_ruler(rec_idx: int) -> bool:
        _bd, dac, lac, mdark, mlight = band_records[rec_idx]
        ac_ref = dac if best_pol == 0 else lac
        sig_m = mdark if best_pol == 0 else mlight
        other_m = mlight if best_pol == 0 else mdark
        if ac_ref is None or sig_m < max(5.0, other_m * 0.55):
            return False
        return ac_ref[best_lag] >= 0.55

    idx_lo = best_idx
    while idx_lo > 0 and _band_matches_ruler(idx_lo - 1):
        idx_lo -= 1
    idx_hi = best_idx
    while idx_hi + 1 < len(band_records) and _band_matches_ruler(idx_hi + 1):
        idx_hi += 1

    d_tick_start = band_records[idx_lo][0]
    d_tick_end = min(max_depth, band_records[idx_hi][0] + band_h)

    # Locate inner boundary of the ruler strip (start before d_tick_end so band_h doesn't overshoot)
    seam_lo = max(1, best_band_d + 2, d_tick_end - band_h - 4)
    seam_scores = [0.0] * (max_depth + 1)
    for d in range(seam_lo, max_depth):
        r_prev = rows_luma[d - 1]
        r_curr = rows_luma[d]
        seam_scores[d] = sum(abs(r_curr[t] - r_prev[t]) for t in range(axis_len)) / axis_len
    mean_seam = sum(seam_scores[seam_lo:max_depth]) / max(1, max_depth - seam_lo)

    search_hi = min(max_depth, d_tick_end + max(6, int(depth_len * 0.14)))
    boundary_d = d_tick_end
    best_seam = 0.0
    for d in range(seam_lo, search_hi):
        if seam_scores[d] > best_seam and seam_scores[d] > mean_seam * 1.45:
            best_seam = seam_scores[d]
            boundary_d = d
    if boundary_d < d_tick_end:
        d_tick_end = boundary_d

    # Verify against dense fabric interior bands to reject striped/dotted/plaid fabrics
    interior_score = 0.0
    for probe_d in range(int_start, max(int_start + 1, int_end - band_h + 1), max(2, band_h // 2)):
        probe_rows = [
            rows_luma_map[probe_d + k]
            for k in range(band_h)
            if (probe_d + k) in rows_luma_map
        ]
        if len(probe_rows) < 2:
            continue
        p_dark, p_light = _band_tick_signals(probe_rows, 0, len(probe_rows), axis_len, win)
        p_sig = p_dark if best_pol == 0 else p_light
        if max(p_sig) >= 4.0:
            p_ac = _autocorr_fft(p_sig, max_lag)
            interior_score = max(interior_score, p_ac[best_lag])

    # Color difference between ruler strip and center fabric
    strip_rgbs = [rows_rgb_map[d] for d in range(0, max(1, boundary_d)) if d in rows_rgb_map]
    if strip_rgbs:
        sr = sum(c[0] for c in strip_rgbs) / len(strip_rgbs)
        sg = sum(c[1] for c in strip_rgbs) / len(strip_rgbs)
        sb = sum(c[2] for c in strip_rgbs) / len(strip_rgbs)
        color_sep = math.sqrt(
            (sr - center_rgb[0]) ** 2 + (sg - center_rgb[1]) ** 2 + (sb - center_rgb[2]) ** 2
        )
    else:
        color_sep = 0.0

    seam_ratio = (best_seam / max(1.0, mean_seam)) if best_seam > 0 else 1.0
    if interior_score >= best_band_score * 0.65 and color_sep < 24.0:
        return None
    if d_tick_end >= max_depth - band_h and interior_score >= 0.45:
        return None

    # Major vs sub-tick hierarchy: identify tick base (highest tick density) vs tick tips
    low_d_sig = _band_tick_signals(
        rows_luma, d_tick_start, min(boundary_d, d_tick_start + band_h), axis_len, win
    )[best_pol]
    high_d_sig = _band_tick_signals(
        rows_luma,
        max(d_tick_start, min(boundary_d - band_h, d_tick_end - band_h)),
        min(boundary_d, d_tick_end),
        axis_len,
        win,
    )[best_pol]

    ticks_grow_toward_high_d = sum(low_d_sig) >= sum(high_d_sig)
    base_sig = low_d_sig if ticks_grow_toward_high_d else high_d_sig
    base_peak = max(base_sig) if base_sig else 0.0

    # Check tick base for finer subdivisions (e.g. 1mm or 1/8" ticks shorter than best_band_d)
    fine_lag = best_lag
    fine_ac = best_ac
    if max(base_sig) >= 5.0:
        base_ac = _autocorr_fft(base_sig, max_lag)
        cand_base_lag, _ = _find_fundamental_lag(base_ac, min_lag, max_lag, axis_len)
        if 2 <= cand_base_lag < best_lag:
            ratio = best_lag / float(cand_base_lag)
            nearest_int = round(ratio)
            if (
                nearest_int in _CANDIDATE_K
                and nearest_int >= 2
                and abs(ratio - nearest_int) <= 0.15
            ):
                fine_lag = cand_base_lag
                fine_ac = base_ac
    tip_sig = base_sig
    step_scan = max(2, band_h // 2)
    scan_range = (
        range(max(d_tick_start, boundary_d - band_h), d_tick_start - 1, -step_scan)
        if ticks_grow_toward_high_d
        else range(d_tick_start, max(d_tick_start + 1, boundary_d - band_h + 1), step_scan)
    )
    for d_probe in scan_range:
        cand_sig = _band_tick_signals(
            rows_luma, d_probe, min(boundary_d, d_probe + band_h), axis_len, win
        )[best_pol]
        if max(cand_sig) >= max(8.0, base_peak * 0.42):
            tip_sig = cand_sig
            break

    tip_ac = _autocorr_fft(tip_sig, max_lag) if max(tip_sig) >= 4.0 else best_ac

    p_fine = _refine_peak_lag(fine_ac, fine_lag)
    cand_k_scores: list[tuple[int, float, float]] = []
    for k in _CANDIDATE_K:
        cand_lag_f = p_fine * k
        cand_lag = round(cand_lag_f)
        if cand_lag > max_lag or axis_len / float(cand_lag) < 1.8:
            continue
        lo = max(min_lag, cand_lag - 2)
        hi = min(max_lag, cand_lag + 2)
        best_local_lag = max(range(lo, hi + 1), key=lambda ll: tip_ac[ll])
        r_tip = tip_ac[best_local_lag]
        cand_k_scores.append((k, r_tip, _refine_peak_lag(tip_ac, best_local_lag)))

    if not cand_k_scores:
        return None

    max_tip_r = max(row[1] for row in cand_k_scores)
    chosen_k, chosen_r, px_major_work = cand_k_scores[0]
    for k, r_tip, refined_lag in cand_k_scores:
        if r_tip >= max(0.35, max_tip_r * 0.78):
            chosen_k = k
            chosen_r = r_tip
            px_major_work = refined_lag
            break

    # Only promote to a larger k if it beats chosen_k by a wide margin (never 1x -> 2x/3x)
    for k, r_tip, refined_lag in cand_k_scores:
        if k > chosen_k and r_tip > chosen_r + 0.16:
            chosen_k = k
            chosen_r = r_tip
            px_major_work = refined_lag

    axis_scale = (orig_w / float(w)) if edge in ("top", "bottom") else (orig_h / float(h))
    depth_scale = (orig_h / float(h)) if edge in ("top", "bottom") else (orig_w / float(w))
    px_per_major_unit = max(1.0, px_major_work * axis_scale)

    unit: RulerUnit
    if unit_override in ("in", "cm"):
        unit = unit_override
    else:
        unit = "cm" if chosen_k in (5, 10) else "in"

    px_per_in = px_per_major_unit * (2.54 if unit == "cm" else 1.0)
    _, ticks_work = _best_tick_phase(tip_sig, px_major_work)
    tick_positions_px = tuple(round(t * axis_scale, 2) for t in ticks_work)

    # Margin ensures ruler border & ticks are completely cropped out
    safety_margin = max(3, int(depth_len * 0.01))
    crop_depth_norm = min(0.45, (boundary_d + safety_margin) / float(depth_len))
    raw_ruler_depth_norm = min(0.45, boundary_d / float(depth_len))

    if edge == "top":
        ruler_box = (0.0, 0.0, 1.0, raw_ruler_depth_norm)
        fx0, fy0, fx1, fy1 = 0.0, crop_depth_norm, 1.0, 1.0
    elif edge == "bottom":
        ruler_box = (0.0, 1.0 - raw_ruler_depth_norm, 1.0, raw_ruler_depth_norm)
        fx0, fy0, fx1, fy1 = 0.0, 0.0, 1.0, 1.0 - crop_depth_norm
    elif edge == "left":
        ruler_box = (0.0, 0.0, raw_ruler_depth_norm, 1.0)
        fx0, fy0, fx1, fy1 = crop_depth_norm, 0.0, 1.0, 1.0
    else:  # right
        ruler_box = (1.0 - raw_ruler_depth_norm, 0.0, raw_ruler_depth_norm, 1.0)
        fx0, fy0, fx1, fy1 = 0.0, 0.0, 1.0 - crop_depth_norm, 1.0

    if square_crop:
        fabric_crop = _fit_centered_square(fx0, fy0, fx1, fy1, orig_w, orig_h)
    else:
        fabric_crop = (fx0, fy0, max(0.05, fx1 - fx0), max(0.05, fy1 - fy0))

    crop_width_in = round((fabric_crop[2] * orig_w) / px_per_in, 2)
    crop_height_in = round((fabric_crop[3] * orig_h) / px_per_in, 2)

    sep_bonus = min(0.25, color_sep / 120.0)
    seam_bonus = min(0.15, max(0.0, seam_ratio - 1.0) * 0.1)
    confidence = min(1.0, max(0.0, best_band_score * 0.75 + sep_bonus + seam_bonus))
    if confidence < 0.35:
        return None

    _ = depth_scale  # kept explicit for symmetry
    unit_lbl = "in" if unit == "in" else "cm"
    summary = (
        f"Ruler detected ({edge} edge): {px_per_major_unit:.1f} px/{unit_lbl} "
        f"({px_per_in:.1f} px/in) · cropped to {crop_width_in:.2f}\" × {crop_height_in:.2f}\""
    )
    return DetectedRuler(
        edge=edge,
        ruler_box_norm=ruler_box,
        fabric_crop_norm=fabric_crop,
        px_per_major_unit=round(px_per_major_unit, 3),
        unit=unit,
        px_per_in=round(px_per_in, 3),
        crop_width_in=crop_width_in,
        crop_height_in=crop_height_in,
        subdivisions=chosen_k,
        confidence=round(confidence, 3),
        tick_positions_px=tick_positions_px,
        summary=summary,
    )


def detect_ruler_in_image(
    img: Image.Image,
    *,
    unit_override: Literal["auto", "in", "cm"] = "auto",
    square_crop: bool = True,
) -> DetectedRuler | None:
    """Detect a physical ruler along any border of ``img`` and compute scale + fabric-only crop."""
    oriented = ImageOps.exif_transpose(img).convert("RGB")
    orig_w, orig_h = oriented.size
    if orig_w < 60 or orig_h < 60:
        return None

    max_side = max(orig_w, orig_h)
    if max_side > 900:
        scale = 900.0 / float(max_side)
        work_img = oriented.resize(
            (max(40, round(orig_w * scale)), max(40, round(orig_h * scale))),
            Image.Resampling.BILINEAR,
        )
    else:
        work_img = oriented

    w, h = work_img.size
    rgb_bytes = work_img.tobytes()
    luma_bytes = work_img.convert("L").tobytes()

    # Mean RGB of center fabric region (dense sampling avoids aliasing with prints)
    cx0, cx1 = max(0, int(w * 0.35)), min(w, int(w * 0.65))
    cy0, cy1 = max(0, int(h * 0.35)), min(h, int(h * 0.65))
    sr = sg = sb = 0.0
    cnt = 0
    for y in range(cy0, cy1, 2):
        for x in range(cx0, cx1, 2):
            bidx = (y * w + x) * 3
            sr += rgb_bytes[bidx]
            sg += rgb_bytes[bidx + 1]
            sb += rgb_bytes[bidx + 2]
            cnt += 1
    center_rgb = (sr / max(1, cnt), sg / max(1, cnt), sb / max(1, cnt))

    candidates: list[DetectedRuler] = []
    for edge in ("bottom", "top", "left", "right"):
        cand = _detect_edge_candidate(
            luma_bytes,
            rgb_bytes,
            w,
            h,
            orig_w,
            orig_h,
            center_rgb,
            edge,  # type: ignore[arg-type]
            unit_override,
            square_crop,
        )
        if cand is not None:
            candidates.append(cand)

    if not candidates:
        return None
    candidates.sort(key=lambda c: c.confidence, reverse=True)
    return candidates[0]


def crop_norm_excluding_ruler_segment(
    img_w: int,
    img_h: int,
    p0: tuple[float, float],
    p1: tuple[float, float],
    *,
    square_crop: bool = True,
    margin_frac: float = 0.02,
) -> tuple[float, float, float, float]:
    """Compute a normalized fabric crop box that excludes a manually drawn edge ruler segment."""
    w = max(1, int(img_w))
    h = max(1, int(img_h))
    dx = abs(p1[0] - p0[0])
    dy = abs(p1[1] - p0[1])

    if dx >= dy:
        avg_y_norm = ((p0[1] + p1[1]) * 0.5) / h
        if avg_y_norm >= 0.5:
            y_cut = max(0.05, min(p0[1], p1[1]) / h - margin_frac)
            fx0, fy0, fx1, fy1 = 0.0, 0.0, 1.0, max(0.1, y_cut)
        else:
            y_cut = min(0.95, max(p0[1], p1[1]) / h + margin_frac)
            fx0, fy0, fx1, fy1 = 0.0, min(0.9, y_cut), 1.0, 1.0
    else:
        avg_x_norm = ((p0[0] + p1[0]) * 0.5) / w
        if avg_x_norm >= 0.5:
            x_cut = max(0.05, min(p0[0], p1[0]) / w - margin_frac)
            fx0, fy0, fx1, fy1 = 0.0, 0.0, max(0.1, x_cut), 1.0
        else:
            x_cut = min(0.95, max(p0[0], p1[0]) / w + margin_frac)
            fx0, fy0, fx1, fy1 = min(0.9, x_cut), 0.0, 1.0, 1.0

    if square_crop:
        return _fit_centered_square(fx0, fy0, fx1, fy1, w, h)
    return (fx0, fy0, max(0.05, fx1 - fx0), max(0.05, fy1 - fy0))
