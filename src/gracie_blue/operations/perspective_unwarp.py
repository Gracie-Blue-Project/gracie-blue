"""OpenCV automatic cutting-mat grid / 4-corner quad detection & perspective unwarp."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image


@dataclass(frozen=True)
class DetectedQuad:
    """Detected quadrilateral region in source pixel coordinates ``[TL, TR, BR, BL]``."""

    corners_px: list[tuple[float, float]]
    width_in: float | None
    height_in: float | None
    method: str  # "grid_hough" | "contour_quad"
    confidence: float


def order_quad_corners(pts: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """Order 4 corner points as ``[top-left, top-right, bottom-right, bottom-left]``."""
    if len(pts) != 4:
        raise ValueError("Expected exactly 4 corner points.")
    arr = np.asarray(pts, dtype=np.float32)
    s = arr.sum(axis=1)
    diff = np.diff(arr, axis=1).ravel()
    tl = arr[int(np.argmin(s))]
    br = arr[int(np.argmax(s))]
    tr = arr[int(np.argmin(diff))]
    bl = arr[int(np.argmax(diff))]
    return [
        (float(tl[0]), float(tl[1])),
        (float(tr[0]), float(tr[1])),
        (float(br[0]), float(br[1])),
        (float(bl[0]), float(bl[1])),
    ]


def _line_intersection(
    l1: tuple[float, float, float],
    l2: tuple[float, float, float],
) -> tuple[float, float] | None:
    """Intersect two lines in ``(a, b, c)`` form where ``a*x + b*y = c``."""
    a1, b1, c1 = l1
    a2, b2, c2 = l2
    det = a1 * b2 - a2 * b1
    if abs(det) < 1e-6:
        return None
    x = (c1 * b2 - c2 * b1) / det
    y = (a1 * c2 - a2 * c1) / det
    return (float(x), float(y))


def _cluster_offsets(vals: Sequence[float], min_gap: float) -> list[float]:
    if not vals:
        return []
    sv = sorted(vals)
    clusters: list[list[float]] = [[sv[0]]]
    for v in sv[1:]:
        if v - clusters[-1][-1] <= min_gap:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return [float(np.median(c)) for c in clusters]


def _detect_hough_grid_quad(
    edges: np.ndarray,
    img_w: int,
    img_h: int,
    *,
    grid_step_in: float,
) -> DetectedQuad | None:
    min_len = max(40, int(min(img_w, img_h) * 0.18))
    lines = cv2.HoughLinesP(
        edges,
        rho=1.0,
        theta=np.pi / 180.0,
        threshold=max(45, int(min(img_w, img_h) * 0.12)),
        minLineLength=min_len,
        maxLineGap=max(12, int(min(img_w, img_h) * 0.04)),
    )
    if lines is None or len(lines) < 6:
        return None

    segs: list[tuple[float, float, float, float, float]] = []
    for raw in np.asarray(lines).reshape(-1, 4):
        x1, y1, x2, y2 = (float(v) for v in raw)
        dx, dy = x2 - x1, y2 - y1
        if math.hypot(dx, dy) < min_len:
            continue
        ang = math.degrees(math.atan2(dy, dx)) % 180.0
        segs.append((x1, y1, x2, y2, ang))
    if len(segs) < 6:
        return None

    # Find dominant angle bucket (0..180 deg) with 10 deg smoothing
    bins = np.zeros(180, dtype=np.float32)
    for x1, y1, x2, y2, ang in segs:
        length = math.hypot(x2 - x1, y2 - y1)
        idx = int(round(ang)) % 180
        bins[idx] += length
    dom_a = int(np.argmax(bins))

    def _ang_dist(a: float, b: float) -> float:
        d = abs(a - b) % 180.0
        return min(d, 180.0 - d)

    group_a = [s for s in segs if _ang_dist(s[4], dom_a) <= 14.0]
    group_b_all = [s for s in segs if 60.0 <= _ang_dist(s[4], dom_a) <= 120.0]
    if len(group_a) < 3 or len(group_b_all) < 3:
        return None

    # Pick dominant secondary orientation inside orthogonal window
    bins_b = np.zeros(180, dtype=np.float32)
    for x1, y1, x2, y2, ang in group_b_all:
        bins_b[int(round(ang)) % 180] += math.hypot(x2 - x1, y2 - y1)
    dom_b = int(np.argmax(bins_b))
    group_b = [s for s in group_b_all if _ang_dist(s[4], dom_b) <= 14.0]
    if len(group_b) < 3:
        return None

    def _bundle_stats(
        group: Sequence[tuple[float, float, float, float, float]],
    ) -> tuple[float, float, list[float], int]:
        angs_rad = [math.radians(s[4]) * 2.0 for s in group]
        mean_ang = 0.5 * math.atan2(
            sum(math.sin(a) for a in angs_rad),
            sum(math.cos(a) for a in angs_rad),
        )
        nx, ny = -math.sin(mean_ang), math.cos(mean_ang)
        offsets = [nx * ((s[0] + s[2]) * 0.5) + ny * ((s[1] + s[3]) * 0.5) for s in group]
        min_gap = max(14.0, min(img_w, img_h) * 0.03)
        clustered = _cluster_offsets(offsets, min_gap=min_gap)
        if len(clustered) < 3:
            return nx, ny, clustered, 0
        diffs = [clustered[i + 1] - clustered[i] for i in range(len(clustered) - 1)]
        med = float(np.median(diffs))
        if med <= 1.0:
            return nx, ny, clustered, 0
        span = clustered[-1] - clustered[0]
        n_steps = max(1, int(round(span / med)))
        return nx, ny, clustered, n_steps

    nax, nay, off_a, steps_a = _bundle_stats(group_a)
    nbx, nby, off_b, steps_b = _bundle_stats(group_b)
    if steps_a < 2 or steps_b < 2:
        return None

    lines_a = [(nax, nay, off_a[0]), (nax, nay, off_a[-1])]
    lines_b = [(nbx, nby, off_b[0]), (nbx, nby, off_b[-1])]
    raw_corners: list[tuple[float, float]] = []
    for la in lines_a:
        for lb in lines_b:
            pt = _line_intersection(la, lb)
            if pt is None:
                return None
            raw_corners.append(pt)

    # Reject wildly out-of-frame intersections
    margin = max(img_w, img_h) * 0.25
    for x, y in raw_corners:
        if x < -margin or x > img_w + margin or y < -margin or y > img_h + margin:
            return None

    ordered = order_quad_corners(raw_corners)
    top_len = math.hypot(ordered[1][0] - ordered[0][0], ordered[1][1] - ordered[0][1])
    left_len = math.hypot(ordered[3][0] - ordered[0][0], ordered[3][1] - ordered[0][1])
    if top_len < min(img_w, img_h) * 0.2 or left_len < min(img_w, img_h) * 0.2:
        return None

    # Match step counts to horizontal vs vertical edges
    if abs(nax) < abs(nbx):
        # group_a lines are mostly horizontal -> steps_a counts vertical intervals (height)
        width_in = steps_b * grid_step_in
        height_in = steps_a * grid_step_in
    else:
        width_in = steps_a * grid_step_in
        height_in = steps_b * grid_step_in

    conf = min(0.98, 0.55 + 0.04 * (len(off_a) + len(off_b)))
    return DetectedQuad(
        corners_px=ordered,
        width_in=round(width_in, 2) if width_in > 0 else None,
        height_in=round(height_in, 2) if height_in > 0 else None,
        method="grid_hough",
        confidence=conf,
    )


def _detect_contour_quad(
    edges: np.ndarray,
    gray: np.ndarray,
    img_w: int,
    img_h: int,
) -> DetectedQuad | None:
    img_area = float(img_w * img_h)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    edge_closed = cv2.dilate(edges, kernel, iterations=2)
    _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    thresh_inv = cv2.bitwise_not(thresh)

    best_quad: list[tuple[float, float]] | None = None
    best_area = 0.0
    for mask in (edge_closed, thresh, thresh_inv):
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        contours = sorted(contours, key=cv2.contourArea, reverse=True)[:15]
        for cnt in contours:
            area = float(cv2.contourArea(cnt))
            if area < img_area * 0.08 or area > img_area * 0.96:
                continue
            perim = cv2.arcLength(cnt, True)
            for eps_frac in (0.02, 0.03, 0.045, 0.06):
                approx = cv2.approxPolyDP(cnt, eps_frac * perim, True)
                if len(approx) == 4 and cv2.isContourConvex(approx):
                    if area > best_area:
                        best_area = area
                        best_quad = [
                            (float(p[0]), float(p[1]))
                            for p in np.asarray(approx).reshape(-1, 2)
                        ]
                    break
        if best_quad is not None:
            break

    if best_quad is None:
        return None
    ordered = order_quad_corners(best_quad)
    return DetectedQuad(
        corners_px=ordered,
        width_in=None,
        height_in=None,
        method="contour_quad",
        confidence=min(0.85, 0.45 + 0.4 * (best_area / img_area)),
    )


def detect_perspective_quad_opencv(
    image: Image.Image,
    *,
    grid_step_in: float = 1.0,
) -> DetectedQuad | None:
    """Detect a cutting-mat grid or dominant 4-corner swatch quad via OpenCV."""
    if image.width < 32 or image.height < 32:
        return None
    rgb = np.asarray(image.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)

    grid_quad = _detect_hough_grid_quad(edges, image.width, image.height, grid_step_in=grid_step_in)
    if grid_quad is not None:
        return grid_quad
    return _detect_contour_quad(edges, blurred, image.width, image.height)


def unwarp_perspective_opencv(
    image: Image.Image,
    corners_px: Sequence[tuple[float, float]],
    *,
    width_in: float | None = None,
    height_in: float | None = None,
    max_px: int = 1024,
) -> tuple[Image.Image, float | None]:
    """Lanczos perspective unwarp from 4 corners; returns ``(warped_image, px_per_in)``."""
    ordered = order_quad_corners(corners_px)
    src = np.asarray(ordered, dtype=np.float32)

    top_w = math.hypot(ordered[1][0] - ordered[0][0], ordered[1][1] - ordered[0][1])
    bot_w = math.hypot(ordered[2][0] - ordered[3][0], ordered[2][1] - ordered[3][1])
    left_h = math.hypot(ordered[3][0] - ordered[0][0], ordered[3][1] - ordered[0][1])
    right_h = math.hypot(ordered[2][0] - ordered[1][0], ordered[2][1] - ordered[1][1])
    avg_w = max(1.0, (top_w + bot_w) * 0.5)
    avg_h = max(1.0, (left_h + right_h) * 0.5)

    if width_in is not None and height_in is not None and width_in > 0 and height_in > 0:
        aspect = width_in / height_in
    else:
        aspect = avg_w / avg_h

    if aspect >= 1.0:
        out_w = max(64, int(round(max_px)))
        out_h = max(64, int(round(max_px / aspect)))
    else:
        out_h = max(64, int(round(max_px)))
        out_w = max(64, int(round(max_px * aspect)))

    dst = np.asarray(
        [[0.0, 0.0], [out_w - 1.0, 0.0], [out_w - 1.0, out_h - 1.0], [0.0, out_h - 1.0]],
        dtype=np.float32,
    )
    mat = cv2.getPerspectiveTransform(src, dst)
    arr = np.asarray(image.convert("RGB"))
    warped = cv2.warpPerspective(
        arr,
        mat,
        (out_w, out_h),
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    )
    px_per_in = (float(out_w) / width_in) if (width_in is not None and width_in > 0) else None
    return Image.fromarray(warped, mode="RGB"), px_per_in
