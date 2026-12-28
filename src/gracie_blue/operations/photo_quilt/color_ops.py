"""Perceptual OKLab color space, image adjustments, focus weighting, and weighted k-means++."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageEnhance


class GenerationCancelledError(Exception):
    """Raised when an in-flight Photo-to-Quilt or Photo-to-FPP generation job is cancelled."""


def _clamp_norm_rect(
    rect: tuple[float, float, float, float] | None,
    *,
    min_span: float = 0.02,
) -> tuple[float, float, float, float] | None:
    if rect is None:
        return None
    x, y, w, h = (float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3]))
    x = max(0.0, min(1.0 - min_span, x))
    y = max(0.0, min(1.0 - min_span, y))
    w = max(min_span, min(1.0 - x, w))
    h = max(min_span, min(1.0 - y, h))
    return (x, y, w, h)


@dataclass(frozen=True)
class PhotoAdjustments:
    """Non-destructive source photo crop and tonal adjustments prior to quilt conversion."""

    crop_norm: tuple[float, float, float, float] | None = None
    brightness: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0
    pre_smooth: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "crop_norm", _clamp_norm_rect(self.crop_norm, min_span=0.04))
        object.__setattr__(self, "brightness", max(0.5, min(1.5, float(self.brightness))))
        object.__setattr__(self, "contrast", max(0.5, min(1.8, float(self.contrast))))
        object.__setattr__(self, "saturation", max(0.0, min(2.0, float(self.saturation))))
        object.__setattr__(self, "pre_smooth", max(0.0, min(3.0, float(self.pre_smooth))))

    @property
    def is_identity(self) -> bool:
        has_crop = self.crop_norm is not None and not (
            abs(self.crop_norm[0]) <= 1e-4
            and abs(self.crop_norm[1]) <= 1e-4
            and abs(self.crop_norm[2] - 1.0) <= 1e-4
            and abs(self.crop_norm[3] - 1.0) <= 1e-4
        )
        return (
            not has_crop
            and abs(self.brightness - 1.0) <= 1e-4
            and abs(self.contrast - 1.0) <= 1e-4
            and abs(self.saturation - 1.0) <= 1e-4
            and self.pre_smooth <= 1e-4
        )


@dataclass(frozen=True)
class FocusRegion:
    """Normalized [0, 1] subject priority region (box + brush strokes) for BSP detail weighting."""

    rect_norm: tuple[float, float, float, float] | None = None
    brush_points: tuple[tuple[float, float, float], ...] = ()
    weight: float = 4.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "rect_norm", _clamp_norm_rect(self.rect_norm, min_span=0.02))
        cleaned_pts: list[tuple[float, float, float]] = []
        for pt in self.brush_points:
            u = max(0.0, min(1.0, float(pt[0])))
            v = max(0.0, min(1.0, float(pt[1])))
            r = max(0.01, min(0.5, float(pt[2])))
            cleaned_pts.append((u, v, r))
        object.__setattr__(self, "brush_points", tuple(cleaned_pts))
        object.__setattr__(self, "weight", max(1.0, min(8.0, float(self.weight))))

    @property
    def is_active(self) -> bool:
        return self.rect_norm is not None or len(self.brush_points) > 0


def srgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    """Convert sRGB array in ``[0, 255]`` with trailing channel dim 3 to OKLab ``(L, a, b)``."""
    arr = np.asarray(rgb, dtype=np.float64) / 255.0
    arr = np.clip(arr, 0.0, 1.0)
    lin = np.where(arr <= 0.04045, arr / 12.92, np.power((arr + 0.055) / 1.055, 2.4))
    r = lin[..., 0]
    g = lin[..., 1]
    b = lin[..., 2]

    l_ch = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m_ch = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s_ch = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b

    l_ = np.cbrt(l_ch)
    m_ = np.cbrt(m_ch)
    s_ = np.cbrt(s_ch)

    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_ok = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return np.stack((L, a, b_ok), axis=-1)


def rgb_tuple_to_oklab(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    """Convert a single sRGB ``(r, g, b)`` tuple in ``[0, 255]`` to OKLab ``(L, a, b)``."""
    res = srgb_to_oklab(np.array(rgb, dtype=np.float64))
    return (float(res[0]), float(res[1]), float(res[2]))


def oklab_dist_sq(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
) -> float:
    """Squared perceptual Euclidean distance in OKLab space."""
    dl = a[0] - b[0]
    da = a[1] - b[1]
    db = a[2] - b[2]
    return dl * dl + da * da + db * db


def nearest_palette_indices_oklab(
    oklab_pts: np.ndarray,
    palette_oklab: np.ndarray,
    *,
    match_by_value: bool = False,
) -> np.ndarray:
    """Return nearest palette index for each ``(N, 3)`` OKLab point against ``(K, 3)`` palette."""
    n = int(oklab_pts.shape[0])
    if n == 0:
        return np.empty((0,), dtype=np.intp)
    out = np.empty((n,), dtype=np.intp)
    chunk = 8192
    for start in range(0, n, chunk):
        end = min(n, start + chunk)
        pts = oklab_pts[start:end]
        if match_by_value:
            diff_l = np.abs(pts[:, 0:1] - palette_oklab[None, :, 0])
            out[start:end] = np.argmin(diff_l, axis=1)
        else:
            diff = pts[:, None, :] - palette_oklab[None, :, :]
            d2 = np.sum(diff * diff, axis=2)
            out[start:end] = np.argmin(d2, axis=1)
    return out


def _bilateral_smooth_rgb(img: Image.Image, strength: float) -> Image.Image:
    """Fast vectorized edge-preserving bilateral filter using OKLab range distance."""
    arr_rgb = np.asarray(img, dtype=np.float32)
    arr_lab = srgb_to_oklab(arr_rgb.astype(np.float64)).astype(np.float32)
    h, w, _ = arr_rgb.shape
    radius = 1 if strength <= 1.2 else (2 if strength <= 2.2 else 3)
    sigma_s = max(0.8, strength * 1.15)
    sigma_r = 0.045 + strength * 0.045
    inv_2s2 = np.float32(1.0 / (2.0 * sigma_s * sigma_s))
    inv_2r2 = np.float32(1.0 / (2.0 * sigma_r * sigma_r))

    pad_rgb = np.pad(arr_rgb, ((radius, radius), (radius, radius), (0, 0)), mode="edge")
    pad_lab = np.pad(arr_lab, ((radius, radius), (radius, radius), (0, 0)), mode="edge")
    l0 = arr_lab[..., 0]
    a0 = arr_lab[..., 1]
    b0 = arr_lab[..., 2]
    pl = pad_lab[..., 0]
    pa = pad_lab[..., 1]
    pb = pad_lab[..., 2]

    accum = arr_rgb.copy()
    w_sum = np.ones((h, w), dtype=np.float32)

    for dy in range(-radius, radius + 1):
        y0 = radius + dy
        for dx in range(-radius, radius + 1):
            if dy == 0 and dx == 0:
                continue
            x0 = radius + dx
            spatial_w = np.float32(math.exp(-(dx * dx + dy * dy) * float(inv_2s2)))
            dl = pl[y0 : y0 + h, x0 : x0 + w] - l0
            da = pa[y0 : y0 + h, x0 : x0 + w] - a0
            db = pb[y0 : y0 + h, x0 : x0 + w] - b0
            range_d2 = dl * dl + da * da + db * db
            weight = spatial_w * np.exp(-range_d2 * inv_2r2)
            accum += weight[:, :, None] * pad_rgb[y0 : y0 + h, x0 : x0 + w]
            w_sum += weight

    denom = np.maximum(w_sum[:, :, None], np.float32(1e-9))
    filtered = np.clip(np.rint(accum / denom), 0, 255).astype(np.uint8)
    return Image.fromarray(filtered, mode="RGB")


def apply_photo_adjustments(
    img: Image.Image,
    adjustments: PhotoAdjustments | None,
    *,
    max_smooth_dim: int = 640,
) -> Image.Image:
    """Apply Brightness, Contrast, Saturation, and edge-preserving Pre-Smooth to an RGB image."""
    out = img.convert("RGB")
    if adjustments is None:
        return out
    if abs(adjustments.brightness - 1.0) > 1e-4:
        out = ImageEnhance.Brightness(out).enhance(adjustments.brightness)
    if abs(adjustments.contrast - 1.0) > 1e-4:
        out = ImageEnhance.Contrast(out).enhance(adjustments.contrast)
    if abs(adjustments.saturation - 1.0) > 1e-4:
        out = ImageEnhance.Color(out).enhance(adjustments.saturation)
    if adjustments.pre_smooth > 1e-4:
        if max(out.size) > max_smooth_dim:
            scale = max_smooth_dim / float(max(out.size))
            nw = max(1, round(out.width * scale))
            nh = max(1, round(out.height * scale))
            out = out.resize((nw, nh), Image.Resampling.BILINEAR)
        out = _bilateral_smooth_rgb(out, adjustments.pre_smooth)
    return out


def build_focus_weight_grid(
    width: int,
    height: int,
    focus: FocusRegion | None,
) -> np.ndarray:
    """Build a ``(height, width)`` pixel weight matrix (1.0 background, ``weight`` in focus)."""
    weights = np.ones((height, width), dtype=np.float64)
    if focus is None or not focus.is_active or width <= 0 or height <= 0:
        return weights

    u = (np.arange(width, dtype=np.float64) + 0.5) / float(width)
    v = (np.arange(height, dtype=np.float64) + 0.5) / float(height)
    uu, vv = np.meshgrid(u, v)
    mask = np.zeros((height, width), dtype=bool)
    if focus.rect_norm is not None:
        rx, ry, rw, rh = focus.rect_norm
        mask |= (uu >= rx) & (uu <= rx + rw) & (vv >= ry) & (vv <= ry + rh)
    for bu, bv, br in focus.brush_points:
        mask |= ((uu - bu) ** 2 + (vv - bv) ** 2) <= (br * br)
    weights[mask] = float(focus.weight)
    return weights


def kmeans_oklab_weighted(
    oklab_pts: np.ndarray,
    weights: np.ndarray,
    k: int,
    *,
    max_iter: int = 12,
    seed: int = 0,
) -> tuple[np.ndarray, np.ndarray]:
    """Deterministic weighted k-means++ clustering in OKLab space.

    Returns ``(centers, cluster_weights)`` sorted by descending cluster weight.
    """
    n = int(oklab_pts.shape[0])
    if n == 0 or k <= 0:
        return (np.empty((0, 3), dtype=np.float64), np.empty((0,), dtype=np.float64))

    w_f32 = np.maximum(np.asarray(weights, dtype=np.float32), np.float32(1e-6))
    pts_f32 = np.asarray(oklab_pts, dtype=np.float32)
    target_k = min(int(k), n)
    rng = np.random.default_rng(seed)

    # K-means++ initialization
    centers_f32 = np.empty((target_k, 3), dtype=np.float32)
    first_idx = int(np.argmax(w_f32))
    centers_f32[0] = pts_f32[first_idx]
    diff0 = pts_f32 - centers_f32[0]
    min_d2 = np.sum(diff0 * diff0, axis=1)

    chosen_count = 1
    for ci in range(1, target_k):
        probs = w_f32.astype(np.float64) * min_d2.astype(np.float64)
        total = float(np.sum(probs))
        if total <= 1e-12:
            break
        probs /= total
        idx = int(rng.choice(n, p=probs))
        centers_f32[ci] = pts_f32[idx]
        chosen_count += 1
        diff_c = pts_f32 - centers_f32[ci]
        d2_c = np.sum(diff_c * diff_c, axis=1)
        min_d2 = np.minimum(min_d2, d2_c)

    centers_f32 = centers_f32[:chosen_count]
    if chosen_count == 1:
        return (
            centers_f32.astype(np.float64),
            np.array([float(np.sum(w_f32))], dtype=np.float64),
        )

    w_pts = pts_f32 * w_f32[:, None]
    labels = np.zeros((n,), dtype=np.intp)
    for it in range(max_iter):
        # Assign points to nearest center
        diff = pts_f32[:, None, :] - centers_f32[None, :, :]
        d2 = np.sum(diff * diff, axis=2)
        new_labels = np.argmin(d2, axis=1)
        if it > 0 and np.array_equal(new_labels, labels):
            break
        labels = new_labels
        w_sum_c = np.bincount(labels, weights=w_f32, minlength=chosen_count)
        non_empty = w_sum_c > 0
        for dim in range(3):
            dim_sum = np.bincount(labels, weights=w_pts[:, dim], minlength=chosen_count)
            centers_f32[non_empty, dim] = (dim_sum[non_empty] / w_sum_c[non_empty]).astype(
                np.float32
            )

    cluster_w = np.bincount(labels, weights=w_f32, minlength=chosen_count).astype(np.float64)
    centers = centers_f32.astype(np.float64)
    keep = cluster_w > 1e-9
    centers = centers[keep]
    cluster_w = cluster_w[keep]
    order = np.argsort(-cluster_w)
    return (centers[order], cluster_w[order])
