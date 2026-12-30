from __future__ import annotations

import colorsys
import csv
import hashlib
import io
import json
import logging
import os
import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError

from gracie_blue.models.assets import Fabric
from gracie_blue.paths import default_data_dir
from gracie_blue.storage.ruler_detect import (
    DetectedRuler as DetectedRuler,
)
from gracie_blue.storage.ruler_detect import (
    crop_norm_excluding_ruler_segment as crop_norm_excluding_ruler_segment,
)
from gracie_blue.storage.ruler_detect import (
    detect_ruler_in_image as detect_ruler_in_image,
)

_LOGGER = logging.getLogger(__name__)


def _normalize_to_rgb(img: Image.Image) -> Image.Image:
    """Convert any PIL image safely to 8-bit RGB (scales 16-bit, composites alpha on white)."""
    oriented = ImageOps.exif_transpose(img)
    mode = oriented.mode
    if mode in ("I;16", "I;16L", "I;16B", "I;16N"):
        arr = oriented.convert("I")
        extrema = arr.getextrema()
        hi = float(extrema[1]) if isinstance(extrema, tuple) else 65535.0
        scale = (255.0 / 65535.0) if hi > 255.0 else 1.0
        return arr.point(lambda v: v * scale).convert("L").convert("RGB")
    if mode == "I":
        extrema = oriented.getextrema()
        lo, hi = (
            (float(extrema[0]), float(extrema[1]))
            if isinstance(extrema, tuple)
            else (0.0, 255.0)
        )
        span = max(1.0, hi - lo)
        if hi > 255.0 or lo < 0.0:
            scale = 255.0 / span
            return oriented.point(lambda v: (v - lo) * scale).convert("L").convert("RGB")
        return oriented.convert("L").convert("RGB")
    if mode in ("RGBA", "LA", "PA") or (mode == "P" and "transparency" in oriented.info):
        rgba = oriented.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(bg, rgba).convert("RGB")
    if mode == "RGB":
        return oriented
    return oriented.convert("RGB")

SUPPORTED_SWATCH_EXTENSIONS: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
)

KNOWN_MANUFACTURERS: dict[str, str] = {
    "moda": "Moda",
    "robert kaufman": "Robert Kaufman",
    "kaufman": "Robert Kaufman",
    "kona": "Robert Kaufman",
    "ruby star": "Ruby Star Society",
    "rubystar": "Ruby Star Society",
    "ruby star society": "Ruby Star Society",
    "art gallery": "Art Gallery Fabrics",
    "agf": "Art Gallery Fabrics",
    "freespirit": "FreeSpirit",
    "free spirit": "FreeSpirit",
    "tula pink": "FreeSpirit",
    "riley blake": "Riley Blake",
    "hoffman": "Hoffman",
    "northcott": "Northcott",
    "wilmington": "Wilmington Prints",
    "andover": "Andover Fabrics",
    "benartex": "Benartex",
    "windham": "Windham Fabrics",
    "michael miller": "Michael Miller",
    "cotton steel": "Cotton + Steel",
    "cotton+steel": "Cotton + Steel",
    "batik textiles": "Batik Textiles",
    "island batik": "Island Batik",
    "timeless treasures": "Timeless Treasures",
    "maywood": "Maywood Studio",
    "dear stella": "Dear Stella",
    "figo": "FIGO Fabrics",
}

_SKU_TOKEN_RE = re.compile(r"^[A-Za-z]{0,4}\d{2,}[A-Za-z0-9\-]*$")


@dataclass(frozen=True)
class SwatchFilenameMetadata:
    """Parsed fabric metadata extracted from a swatch filename."""

    name: str
    manufacturer: str | None = None
    collection: str | None = None
    sku: str | None = None


def default_swatch_dir() -> Path:
    return default_data_dir() / "swatches"


def analyze_hex_color(color_hex: str) -> tuple[float, float]:
    """Return (hue_deg [0..360), perceptual_value [0..100]) for a hex color string."""
    cleaned = color_hex.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) != 6:
        return (0.0, 50.0)
    try:
        r = int(cleaned[0:2], 16) / 255.0
        g = int(cleaned[2:4], 16) / 255.0
        b = int(cleaned[4:6], 16) / 255.0
    except ValueError:
        return (0.0, 50.0)
    h, _s, _v = colorsys.rgb_to_hsv(r, g, b)
    # Rec.601 perceptual luminance in [0, 100]
    value_pct = (0.299 * r + 0.587 * g + 0.114 * b) * 100.0
    return (round((h * 360.0) % 360.0, 2), round(value_pct, 2))


def analyze_image_color(img: Image.Image) -> tuple[str, float, float]:
    """Extract representative (hex_color, hue_deg, perceptual_value) from a PIL Image."""
    small = _normalize_to_rgb(img).resize((1, 1), Image.Resampling.BILINEAR)
    pixel = small.getpixel((0, 0))
    assert isinstance(pixel, tuple)
    r, g, b = int(pixel[0]), int(pixel[1]), int(pixel[2])
    hex_str = f"#{r:02X}{g:02X}{b:02X}"
    hue_deg, value_pct = analyze_hex_color(hex_str)
    return (hex_str, hue_deg, value_pct)


def swatch_scale_from_ruler(
    pixel_distance: float,
    known_inches: float,
    crop_width_px: float,
) -> float:
    """Compute physical swatch width in inches from a drawn calibration ruler segment."""
    if pixel_distance <= 0 or known_inches <= 0 or crop_width_px <= 0:
        raise ValueError("pixel_distance, known_inches, and crop_width_px must be positive.")
    px_per_in = pixel_distance / known_inches
    return round(crop_width_px / px_per_in, 3)


def read_image_dpi_scale_in(
    img: Image.Image,
    *,
    crop_width_px: float | None = None,
    min_scanner_dpi: float = 100.0,
) -> tuple[float, float] | None:
    """Read scanner DPI from image metadata and compute physical width in inches.

    Returns ``(dpi, width_in)`` when a plausible physical scan DPI (``>= min_scanner_dpi``)
    is embedded, or ``None`` for web/phone images lacking physical DPI metadata.
    """
    raw_dpi = img.info.get("dpi")
    if raw_dpi is None:
        return None
    if isinstance(raw_dpi, (tuple, list)) and len(raw_dpi) >= 1:
        try:
            x_dpi = float(raw_dpi[0])
        except (TypeError, ValueError):
            return None
    else:
        try:
            x_dpi = float(raw_dpi)
        except (TypeError, ValueError):
            return None

    if x_dpi < min_scanner_dpi or x_dpi > 4800.0:
        return None
    width_px = float(crop_width_px) if crop_width_px is not None else float(img.width)
    if width_px <= 0:
        return None
    scale_in = round(width_px / x_dpi, 3)
    if scale_in <= 0.1 or scale_in > 120.0:
        return None
    return (round(x_dpi, 1), scale_in)


def _order_quad_corners(
    corners: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Order 4 arbitrary corner points as [top-left, top-right, bottom-right, bottom-left]."""
    pts = [(float(x), float(y)) for x, y in corners]
    if len(pts) != 4:
        raise ValueError("Perspective straightening requires exactly 4 corner points.")
    # Sort by y into top pair and bottom pair, then left-to-right within each pair
    by_y = sorted(pts, key=lambda p: (p[1], p[0]))
    top = sorted(by_y[:2], key=lambda p: p[0])
    bottom = sorted(by_y[2:], key=lambda p: p[0])
    return [top[0], top[1], bottom[1], bottom[0]]


def _solve_linear_8x8(matrix: list[list[float]], rhs: list[float]) -> list[float]:
    """Solve an 8x8 linear system Ax = b via Gaussian elimination with partial pivoting."""
    n = 8
    aug = [list(matrix[i]) + [rhs[i]] for i in range(n)]
    for col in range(n):
        pivot_row = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[pivot_row][col]) < 1e-12:
            raise ValueError("Degenerate perspective quadrilateral; corners must not be collinear.")
        if pivot_row != col:
            aug[col], aug[pivot_row] = aug[pivot_row], aug[col]
        pivot = aug[col][col]
        for j in range(col, n + 1):
            aug[col][j] /= pivot
        for r in range(n):
            if r == col:
                continue
            factor = aug[r][col]
            if abs(factor) > 1e-15:
                for j in range(col, n + 1):
                    aug[r][j] -= factor * aug[col][j]
    return [aug[i][n] for i in range(n)]


def perspective_straighten_image(
    img: Image.Image,
    corners_px: Sequence[tuple[float, float]],
    *,
    output_px: int = 1024,
) -> Image.Image:
    """De-warp a tilted quadrilateral (e.g. phone photo on a cutting mat) into a square tile."""
    ordered = _order_quad_corners(corners_px)
    side = max(32, int(output_px))
    dst = [(0.0, 0.0), (float(side), 0.0), (float(side), float(side)), (0.0, float(side))]

    # Pillow's PERSPECTIVE transform maps destination (x, y) -> source (X, Y)
    matrix: list[list[float]] = []
    rhs: list[float] = []
    for (dx, dy), (sx, sy) in zip(dst, ordered, strict=True):
        matrix.append([dx, dy, 1.0, 0.0, 0.0, 0.0, -sx * dx, -sx * dy])
        rhs.append(sx)
        matrix.append([0.0, 0.0, 0.0, dx, dy, 1.0, -sy * dx, -sy * dy])
        rhs.append(sy)

    coeffs = _solve_linear_8x8(matrix, rhs)
    rgb = _normalize_to_rgb(img)
    return rgb.transform(
        (side, side),
        Image.Transform.PERSPECTIVE,
        coeffs,
        resample=Image.Resampling.BICUBIC,
    )


def white_balance_by_sample(
    img: Image.Image,
    sample_rgb: tuple[int, int, int],
    *,
    strength: float = 1.0,
) -> Image.Image:
    """Color-balance a swatch photo using a clicked neutral white/gray reference pixel."""
    sr, sg, sb = (max(8.0, float(c)) for c in sample_rgb)
    avg = (sr + sg + sb) / 3.0
    s = max(0.0, min(1.0, float(strength)))
    gains = [
        1.0 + s * (max(0.55, min(1.85, avg / ch)) - 1.0)
        for ch in (sr, sg, sb)
    ]
    rgb = _normalize_to_rgb(img)
    r_band, g_band, b_band = rgb.split()
    bands = [
        band.point([max(0, min(255, round(v * gain))) for v in range(256)])
        for band, gain in zip((r_band, g_band, b_band), gains, strict=True)
    ]
    return Image.merge("RGB", tuple(bands))  # type: ignore[arg-type]


def auto_trim_swatch_borders(
    img: Image.Image,
    *,
    tolerance: int = 18,
    max_trim_fraction: float = 0.22,
) -> Image.Image:
    """Trim uniform vendor card margins or scanner edge strips from a swatch image."""
    rgb = _normalize_to_rgb(img)
    w, h = rgb.size
    if w < 16 or h < 16:
        return rgb

    # Downsample to inspect borders cleanly & fast
    probe_w = min(w, 256)
    probe_h = min(h, 256)
    probe = rgb.resize((probe_w, probe_h), Image.Resampling.BILINEAR)
    px = probe.load()
    assert px is not None

    corners = [
        px[0, 0],
        px[probe_w - 1, 0],
        px[0, probe_h - 1],
        px[probe_w - 1, probe_h - 1],
    ]
    # Use median corner color as candidate background border color
    bg = tuple(sorted(int(c[ch]) for c in corners)[1] for ch in range(3))

    def _is_border_row(y: int) -> bool:
        diffs = 0
        for x in range(probe_w):
            r, g, b = px[x, y]
            if max(abs(r - bg[0]), abs(g - bg[1]), abs(b - bg[2])) <= tolerance:
                diffs += 1
        return (diffs / probe_w) >= 0.92

    def _is_border_col(x: int) -> bool:
        diffs = 0
        for y in range(probe_h):
            r, g, b = px[x, y]
            if max(abs(r - bg[0]), abs(g - bg[1]), abs(b - bg[2])) <= tolerance:
                diffs += 1
        return (diffs / probe_h) >= 0.92

    # If the entire image is uniform (e.g. solid fabric), do not trim anything
    center = px[probe_w // 2, probe_h // 2]
    if max(abs(center[ch] - bg[ch]) for ch in range(3)) <= tolerance:
        interior_same = sum(
            1
            for yy in range(probe_h // 4, (3 * probe_h) // 4, max(1, probe_h // 16))
            for xx in range(probe_w // 4, (3 * probe_w) // 4, max(1, probe_w // 16))
            if max(abs(px[xx, yy][ch] - bg[ch]) for ch in range(3)) <= tolerance
        )
        total_samples = len(range(probe_h // 4, (3 * probe_h) // 4, max(1, probe_h // 16))) * len(
            range(probe_w // 4, (3 * probe_w) // 4, max(1, probe_w // 16))
        )
        if total_samples > 0 and (interior_same / total_samples) >= 0.9:
            return rgb

    max_tx = max(1, int(probe_w * max_trim_fraction))
    max_ty = max(1, int(probe_h * max_trim_fraction))

    top = 0
    while top < max_ty and _is_border_row(top):
        top += 1
    bottom = 0
    while bottom < max_ty and _is_border_row(probe_h - 1 - bottom):
        bottom += 1
    left = 0
    while left < max_tx and _is_border_col(left):
        left += 1
    right = 0
    while right < max_tx and _is_border_col(probe_w - 1 - right):
        right += 1

    if top == 0 and bottom == 0 and left == 0 and right == 0:
        return rgb

    x0 = int(round((left / probe_w) * w))
    y0 = int(round((top / probe_h) * h))
    x1 = w - int(round((right / probe_w) * w))
    y1 = h - int(round((bottom / probe_h) * h))
    if x1 - x0 < 16 or y1 - y0 < 16:
        return rgb
    return rgb.crop((x0, y0, x1, y1))


def parse_swatch_filename_metadata(filename: str) -> SwatchFilenameMetadata:
    """Infer fabric name, manufacturer, collection, and SKU from a structured swatch filename."""
    stem = Path(filename).stem.strip()
    if not stem:
        return SwatchFilenameMetadata(name="Custom Fabric")

    # Split primarily on underscores or double-spaces/delimiters to preserve hyphenated SKUs
    raw_parts = [p.strip() for p in re.split(r"[_\s]+", stem) if p.strip()]
    if not raw_parts:
        return SwatchFilenameMetadata(name="Custom Fabric")

    manufacturer: str | None = None
    collection: str | None = None
    sku: str | None = None
    remaining = list(raw_parts)

    # Check 2-word and 1-word manufacturer prefixes (also hyphen-normalized like Robert-Kaufman)
    if len(remaining) >= 2:
        two_word = f"{remaining[0]} {remaining[1]}".replace("-", " ").lower()
        if two_word in KNOWN_MANUFACTURERS:
            manufacturer = KNOWN_MANUFACTURERS[two_word]
            remaining = remaining[2:]
    if manufacturer is None and remaining:
        one_word = remaining[0].replace("-", " ").lower()
        if one_word in KNOWN_MANUFACTURERS:
            manufacturer = KNOWN_MANUFACTURERS[one_word]
            if one_word == "kona":
                collection = "Kona Solids"
            elif one_word == "tula pink":
                collection = "Tula Pink"
            remaining = remaining[1:]

    # Extract SKU token (e.g. 30150-11, K001-1339, RS4094-12)
    kept: list[str] = []
    for tok in remaining:
        if sku is None and _SKU_TOKEN_RE.match(tok):
            sku = tok.upper()
            continue
        kept.append(tok)

    # If we recognized a manufacturer and still have >= 2 tokens (and no collection yet),
    # treat the first token as the collection and the rest as the color/print name.
    if manufacturer is not None and collection is None and len(kept) >= 2:
        collection = kept[0].replace("-", " ").title()
        name_tokens = kept[1:]
    else:
        name_tokens = kept

    clean_name = " ".join(t.replace("-", " ") for t in name_tokens).strip()
    if clean_name:
        if manufacturer is not None or sku is not None:
            clean_name = clean_name.title()
    elif collection:
        clean_name = f"{collection} {sku}" if sku else collection
    elif sku:
        clean_name = f"{manufacturer} {sku}" if manufacturer else sku
    else:
        clean_name = stem.replace("_", " ").replace("-", " ").strip()

    return SwatchFilenameMetadata(
        name=clean_name,
        manufacturer=manufacturer,
        collection=collection,
        sku=sku,
    )


def split_multi_swatch_image(
    img: Image.Image,
    regions_norm: Sequence[tuple[float, float, float, float]],
    *,
    level_lighting: bool = False,
    auto_trim: bool = False,
    max_tile_px: int = 1024,
) -> list[Image.Image]:
    """Crop and normalize multiple swatch regions from a single flatbed scan."""
    oriented = _normalize_to_rgb(img)
    tiles: list[Image.Image] = []
    for nx, ny, nw, nh in regions_norm:
        w, h = oriented.size
        x0 = max(0, min(w - 1, round(nx * w)))
        y0 = max(0, min(h - 1, round(ny * h)))
        x1 = max(x0 + 1, min(w, round((nx + nw) * w)))
        y1 = max(y0 + 1, min(h, round((ny + nh) * h)))
        sub = oriented.crop((x0, y0, x1, y1))
        if auto_trim:
            sub = auto_trim_swatch_borders(sub)
        tiles.append(
            prepare_swatch_image(
                sub,
                square_crop=True,
                level_lighting=level_lighting,
                max_tile_px=max_tile_px,
            )
        )
    return tiles


def _level_image_lighting(rgb: Image.Image) -> Image.Image:
    """Gently flatten uneven photo illumination / vignetting while preserving hue."""
    w, h = rgb.size
    radius = max(8.0, min(w, h) * 0.12)
    blurred = rgb.filter(ImageFilter.GaussianBlur(radius=radius))

    # Mean luminance of blurred illumination field
    mean_rgb = rgb.resize((1, 1), Image.Resampling.BILINEAR).getpixel((0, 0))
    assert isinstance(mean_rgb, tuple)
    mr, mg, mb = float(mean_rgb[0]), float(mean_rgb[1]), float(mean_rgb[2])

    src_bytes = rgb.tobytes()
    blur_bytes = blurred.tobytes()
    out = bytearray(len(src_bytes))

    # Blend 65% flattened illumination with 35% original to avoid washing out large motifs
    strength = 0.65
    for idx in range(0, len(src_bytes), 3):
        for ch, target_mean in ((0, mr), (1, mg), (2, mb)):
            orig = src_bytes[idx + ch]
            local = max(12.0, float(blur_bytes[idx + ch]))
            corrected = orig * (target_mean / local)
            blended = orig * (1.0 - strength) + corrected * strength
            out[idx + ch] = max(0, min(255, round(blended)))

    return Image.frombytes("RGB", (w, h), bytes(out))


def prepare_swatch_image(
    img: Image.Image,
    *,
    crop_norm: tuple[float, float, float, float] | None = None,
    square_crop: bool = True,
    level_lighting: bool = False,
    max_tile_px: int = 1024,
) -> Image.Image:
    """Normalize an uploaded fabric image (EXIF orient, crop, light-level, cap size)."""
    oriented = _normalize_to_rgb(img)
    w, h = oriented.size

    if crop_norm is not None:
        nx, ny, nw, nh = crop_norm
        x0 = max(0, min(w - 1, round(nx * w)))
        y0 = max(0, min(h - 1, round(ny * h)))
        x1 = max(x0 + 1, min(w, round((nx + nw) * w)))
        y1 = max(y0 + 1, min(h, round((ny + nh) * h)))
        oriented = oriented.crop((x0, y0, x1, y1))

    if square_crop:
        cw, ch = oriented.size
        if cw != ch:
            side = min(cw, ch)
            sx0 = (cw - side) // 2
            sy0 = (ch - side) // 2
            oriented = oriented.crop((sx0, sy0, sx0 + side, sy0 + side))

    if level_lighting:
        oriented = _level_image_lighting(oriented)

    cw, ch = oriented.size
    longest = max(cw, ch)
    if max_tile_px > 0 and longest > max_tile_px:
        scale = max_tile_px / float(longest)
        new_w = max(1, round(cw * scale))
        new_h = max(1, round(ch * scale))
        oriented = oriented.resize((new_w, new_h), Image.Resampling.LANCZOS)

    return oriented


@dataclass(frozen=True)
class IngestedSwatch:
    """Result of normalizing and storing a fabric swatch in the managed SwatchStore."""

    swatch_hash: str
    tile_path: Path
    thumb_path: Path
    color_hex: str
    color_hue: float
    color_value: float
    tile_width_px: int
    tile_height_px: int
    deduplicated: bool


class SwatchStore:
    """Manages SHA-256 deduplicated normalized fabric tiles and thumbnails."""

    def __init__(self, root_dir: Path | str | None = None) -> None:
        self._root = Path(root_dir) if root_dir is not None else default_swatch_dir()
        self._tiles_dir = self._root / "tiles"
        self._thumbs_dir = self._root / "thumbs"

    @property
    def root_dir(self) -> Path:
        return self._root

    @property
    def tiles_dir(self) -> Path:
        return self._tiles_dir

    @property
    def thumbs_dir(self) -> Path:
        return self._thumbs_dir

    def ingest_image(
        self,
        source_path: Path | str,
        *,
        crop_norm: tuple[float, float, float, float] | None = None,
        square_crop: bool = True,
        level_lighting: bool = False,
        max_tile_px: int = 1024,
        thumb_px: int = 128,
    ) -> IngestedSwatch:
        """Load, normalize, hash-deduplicate, and store tile + thumbnail derivatives."""
        src = Path(source_path)
        if not src.is_file():
            raise FileNotFoundError(f"Swatch image not found: {src}")

        with Image.open(src) as img:
            normalized = prepare_swatch_image(
                img,
                crop_norm=crop_norm,
                square_crop=square_crop,
                level_lighting=level_lighting,
                max_tile_px=max_tile_px,
            )

        return self.ingest_pil_image(normalized, thumb_px=thumb_px)

    @staticmethod
    def _atomic_save_pil(
        image: Image.Image,
        target: Path,
        *,
        fmt: str,
        save_kwargs: dict[str, object],
    ) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(target.parent),
            prefix=f".{target.name}.",
            suffix=target.suffix,
        )
        os.close(fd)
        try:
            image.save(tmp_name, format=fmt, **save_kwargs)
            os.replace(tmp_name, target)
        except BaseException:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    @staticmethod
    def _is_valid_image_file(path: Path) -> bool:
        try:
            if not path.is_file() or path.stat().st_size == 0:
                return False
            with Image.open(path) as probe:
                probe.verify()
            return True
        except (OSError, UnidentifiedImageError, ValueError):
            return False

    def regenerate_thumbnail(
        self,
        tile_path: Path | str,
        swatch_hash: str,
        *,
        thumb_px: int = 128,
    ) -> Path:
        """Regenerate a missing or corrupted thumbnail from an existing tile."""
        src = Path(tile_path)
        ext = src.suffix.lower()
        use_webp = ext == ".webp"
        fmt = "WEBP" if use_webp else "PNG"
        thumb_path = self._thumbs_dir / f"{swatch_hash}{ext}"
        with Image.open(src) as tile_img:
            rgb = _normalize_to_rgb(tile_img)
            thumb = ImageOps.fit(
                rgb,
                (thumb_px, thumb_px),
                method=Image.Resampling.LANCZOS,
            )
        thumb_kwargs: dict[str, object] = {"quality": 85} if use_webp else {"optimize": True}
        self._atomic_save_pil(thumb, thumb_path, fmt=fmt, save_kwargs=thumb_kwargs)
        return thumb_path

    def ingest_pil_image(
        self,
        normalized_rgb: Image.Image,
        *,
        thumb_px: int = 128,
    ) -> IngestedSwatch:
        """Store an already-normalized RGB PIL image as tile + thumbnail with SHA-256 dedupe."""
        Image.init()
        rgb = _normalize_to_rgb(normalized_rgb)
        w, h = rgb.size
        digest = hashlib.sha256(
            f"{w}x{h}:".encode("ascii") + rgb.tobytes()
        ).hexdigest()[:24]

        self._tiles_dir.mkdir(parents=True, exist_ok=True)
        self._thumbs_dir.mkdir(parents=True, exist_ok=True)

        # Prefer WebP for compact storage; gracefully fall back to PNG if unavailable
        use_webp = "WEBP" in Image.SAVE
        ext = ".webp" if use_webp else ".png"
        fmt = "WEBP" if use_webp else "PNG"

        tile_path = self._tiles_dir / f"{digest}{ext}"
        thumb_path = self._thumbs_dir / f"{digest}{ext}"

        tile_ok = self._is_valid_image_file(tile_path)
        thumb_ok = self._is_valid_image_file(thumb_path)
        deduplicated = tile_ok and thumb_ok

        if not tile_ok:
            save_kwargs: dict[str, object] = (
                {"quality": 90, "method": 4} if use_webp else {"optimize": True}
            )
            self._atomic_save_pil(rgb, tile_path, fmt=fmt, save_kwargs=save_kwargs)

        if not thumb_ok:
            thumb = ImageOps.fit(
                rgb,
                (thumb_px, thumb_px),
                method=Image.Resampling.LANCZOS,
            )
            thumb_kwargs: dict[str, object] = (
                {"quality": 85} if use_webp else {"optimize": True}
            )
            self._atomic_save_pil(thumb, thumb_path, fmt=fmt, save_kwargs=thumb_kwargs)

        color_hex, hue_deg, value_pct = analyze_image_color(rgb)
        return IngestedSwatch(
            swatch_hash=digest,
            tile_path=tile_path,
            thumb_path=thumb_path,
            color_hex=color_hex,
            color_hue=hue_deg,
            color_value=value_pct,
            tile_width_px=w,
            tile_height_px=h,
            deduplicated=deduplicated,
        )


def import_fabric_folder(
    folder_path: Path | str,
    swatch_store: SwatchStore,
    *,
    manufacturer: str | None = None,
    collection: str | None = None,
    fabric_type: str = "print",
    swatch_scale_in: float = 4.0,
    width_in: float = 42.0,
    tags: list[str] | None = None,
    level_lighting: bool = False,
    auto_dpi_scale: bool = True,
    auto_trim: bool = False,
    parse_filenames: bool = True,
) -> list[Fabric]:
    """Batch-ingest every supported image in a folder into Fabric records."""
    folder = Path(folder_path)
    if not folder.is_dir():
        raise NotADirectoryError(f"Fabric folder not found: {folder}")

    tag_list = [t.strip() for t in (tags or []) if t.strip()]
    fabrics: list[Fabric] = []
    for candidate in sorted(folder.iterdir()):
        if not candidate.is_file():
            continue
        if candidate.name.startswith("._"):
            continue
        if candidate.suffix.lower() not in SUPPORTED_SWATCH_EXTENSIONS:
            continue

        resolved_scale = swatch_scale_in
        try:
            with Image.open(candidate) as raw_img:
                img_for_crop = auto_trim_swatch_borders(raw_img) if auto_trim else raw_img
                crop_side = float(min(img_for_crop.width, img_for_crop.height))
                if auto_dpi_scale:
                    dpi_info = read_image_dpi_scale_in(raw_img, crop_width_px=crop_side)
                    if dpi_info is not None:
                        resolved_scale = dpi_info[1]
                normalized = prepare_swatch_image(
                    img_for_crop,
                    square_crop=True,
                    level_lighting=level_lighting,
                )
            ingested = swatch_store.ingest_pil_image(normalized)
        except (OSError, UnidentifiedImageError, ValueError) as exc:
            _LOGGER.warning("Skipping unreadable swatch image %s: %s", candidate, exc)
            continue

        if parse_filenames:
            parsed = parse_swatch_filename_metadata(candidate.name)
            fab_name = parsed.name
            fab_mfr = manufacturer or parsed.manufacturer
            fab_coll = collection or parsed.collection
            fab_notes = f"SKU: {parsed.sku}" if parsed.sku else None
        else:
            fab_name = candidate.stem.replace("_", " ").replace("-", " ").strip() or candidate.stem
            fab_mfr = manufacturer
            fab_coll = collection
            fab_notes = None

        fabrics.append(
            Fabric(
                name=fab_name,
                color_hex=ingested.color_hex,
                manufacturer=fab_mfr,
                collection=fab_coll,
                fabric_type=fabric_type,
                image_path=str(ingested.tile_path),
                thumb_path=str(ingested.thumb_path),
                swatch_hash=ingested.swatch_hash,
                swatch_scale_in=resolved_scale,
                width_in=width_in,
                notes=fab_notes,
                color_hue=ingested.color_hue,
                color_value=ingested.color_value,
                tags=list(tag_list),
            )
        )
    return fabrics


def parse_solids_csv(
    csv_text: str,
    *,
    default_manufacturer: str | None = None,
    default_collection: str | None = None,
    default_width_in: float = 42.0,
) -> list[Fabric]:
    """Parse a solid fabric color card CSV (e.g., Kona / Moda Bella) into Fabrics."""
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        return []

    fabrics: list[Fabric] = []
    for raw_row in reader:
        row = {
            (k.strip().lower() if k else ""): (v.strip() if v else "")
            for k, v in raw_row.items()
        }
        name = row.get("name") or row.get("color_name") or row.get("fabric") or ""
        raw_hex = row.get("color_hex") or row.get("hex") or row.get("color") or ""
        if not name or not raw_hex:
            continue
        if not raw_hex.startswith("#"):
            raw_hex = f"#{raw_hex}"
        raw_hex = raw_hex.upper()

        mfr = row.get("manufacturer") or row.get("brand") or default_manufacturer
        coll = row.get("collection") or default_collection
        ftype = row.get("fabric_type") or row.get("type") or "solid"
        raw_w = row.get("width_in") or row.get("wof")
        try:
            wof = float(raw_w) if raw_w else default_width_in
        except ValueError:
            wof = default_width_in
        raw_tags = row.get("tags", "")
        tags = [t.strip() for t in raw_tags.replace(";", ",").split(",") if t.strip()]
        notes = row.get("notes") or None

        hue_deg, val_pct = analyze_hex_color(raw_hex)
        fabrics.append(
            Fabric(
                name=name,
                color_hex=raw_hex,
                manufacturer=mfr,
                collection=coll,
                fabric_type=ftype,
                width_in=max(1.0, wof),
                notes=notes,
                color_hue=hue_deg,
                color_value=val_pct,
                tags=tags,
            )
        )
    return fabrics


def parse_solids_json(
    json_text: str,
    *,
    default_manufacturer: str | None = None,
    default_collection: str | None = None,
    default_width_in: float = 42.0,
) -> list[Fabric]:
    """Parse a JSON array (or {'fabrics': [...]}) of solid color cards into Fabrics."""
    parsed = json.loads(json_text)
    if isinstance(parsed, dict):
        items = parsed.get("fabrics", [])
    elif isinstance(parsed, list):
        items = parsed
    else:
        raise ValueError("Solids JSON must be a list or an object containing 'fabrics'.")

    fabrics: list[Fabric] = []
    for entry in items:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name", "")).strip()
        raw_hex = str(entry.get("color_hex") or entry.get("hex") or "").strip()
        if not name or not raw_hex:
            continue
        if not raw_hex.startswith("#"):
            raw_hex = f"#{raw_hex}"
        raw_hex = raw_hex.upper()
        hue_deg, val_pct = analyze_hex_color(raw_hex)
        raw_tags = entry.get("tags", [])
        tags = (
            [str(t).strip() for t in raw_tags if str(t).strip()]
            if isinstance(raw_tags, list)
            else []
        )
        fabrics.append(
            Fabric(
                name=name,
                color_hex=raw_hex,
                manufacturer=entry.get("manufacturer") or default_manufacturer,
                collection=entry.get("collection") or default_collection,
                fabric_type=str(entry.get("fabric_type", "solid")),
                width_in=float(entry.get("width_in", default_width_in)),
                notes=entry.get("notes"),
                color_hue=hue_deg,
                color_value=val_pct,
                tags=tags,
            )
        )
    return fabrics


def import_solids_file(
    path: Path | str,
    *,
    default_manufacturer: str | None = None,
    default_collection: str | None = None,
    default_width_in: float = 42.0,
) -> list[Fabric]:
    """Import a CSV or JSON solid fabric color card file."""
    file_path = Path(path)
    text = file_path.read_text(encoding="utf-8")
    if file_path.suffix.lower() == ".json":
        return parse_solids_json(
            text,
            default_manufacturer=default_manufacturer,
            default_collection=default_collection,
            default_width_in=default_width_in,
        )
    return parse_solids_csv(
        text,
        default_manufacturer=default_manufacturer,
        default_collection=default_collection,
        default_width_in=default_width_in,
    )


def export_fabrics_csv(fabrics: Sequence[Fabric]) -> str:
    """Serialize fabrics to a CSV color/catalog sheet compatible with ``parse_solids_csv``."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "name",
            "color_hex",
            "manufacturer",
            "collection",
            "fabric_type",
            "width_in",
            "swatch_scale_in",
            "tags",
            "notes",
            "is_favorite",
        ]
    )
    for fab in fabrics:
        writer.writerow(
            [
                fab.name,
                fab.color_hex,
                fab.manufacturer or "",
                fab.collection or "",
                fab.fabric_type,
                f"{fab.width_in:g}",
                f"{fab.swatch_scale_in:g}",
                ", ".join(fab.tags),
                fab.notes or "",
                "1" if fab.is_favorite else "0",
            ]
        )
    return buf.getvalue()


def export_fabrics_json(fabrics: Sequence[Fabric]) -> str:
    """Serialize fabrics to a JSON catalog object compatible with ``parse_solids_json``."""
    payload = {
        "fabrics": [
            {
                "name": fab.name,
                "color_hex": fab.color_hex,
                "manufacturer": fab.manufacturer,
                "collection": fab.collection,
                "fabric_type": fab.fabric_type,
                "width_in": fab.width_in,
                "swatch_scale_in": fab.swatch_scale_in,
                "tags": list(fab.tags),
                "notes": fab.notes,
                "is_favorite": bool(fab.is_favorite),
            }
            for fab in fabrics
        ]
    }
    return json.dumps(payload, indent=2)
