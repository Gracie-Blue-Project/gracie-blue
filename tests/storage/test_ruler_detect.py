from __future__ import annotations

import pytest
from PIL import Image, ImageDraw

from gracie_blue.storage import (
    crop_norm_excluding_ruler_segment,
    detect_ruler_in_image,
)
from gracie_blue.storage.ruler_detect import RulerEdge


def _make_fabric_with_ruler(
    *,
    width: int = 800,
    height: int = 640,
    edge: RulerEdge = "bottom",
    px_per_unit: int = 80,
    subdivisions: int = 8,
    ruler_depth: int = 72,
    dark_ruler: bool = False,
) -> Image.Image:
    """Synthesize a patterned fabric swatch photo with a ruler strip on one border."""
    img = Image.new("RGB", (width, height), (52, 86, 130))
    draw = ImageDraw.Draw(img)

    # Subtle woven/dot pattern in the fabric area so it isn't flat
    for y in range(16, height, 34):
        for x in range(16, width, 34):
            draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=(215, 195, 135))

    ruler_bg = (30, 34, 40) if dark_ruler else (246, 244, 236)
    tick_col = (245, 245, 245) if dark_ruler else (18, 20, 24)
    border_col = (80, 90, 100) if dark_ruler else (160, 160, 155)

    if edge == "bottom":
        y0 = height - ruler_depth
        draw.rectangle((0, y0, width, height), fill=ruler_bg)
        draw.line((0, y0, width, y0), fill=border_col, width=2)
        step = px_per_unit / float(subdivisions)
        n_ticks = int(width / step) + 1
        for i in range(n_ticks):
            tx = round(i * step)
            if i % subdivisions == 0:
                tlen = int(ruler_depth * 0.72)
                lw = 3
            elif subdivisions >= 4 and i % (subdivisions // 2) == 0:
                tlen = int(ruler_depth * 0.48)
                lw = 2
            elif subdivisions == 8 and i % 2 == 0:
                tlen = int(ruler_depth * 0.34)
                lw = 1
            else:
                tlen = int(ruler_depth * 0.24)
                lw = 1
            draw.line((tx, y0, tx, y0 + tlen), fill=tick_col, width=lw)
    elif edge == "top":
        y1 = ruler_depth
        draw.rectangle((0, 0, width, y1), fill=ruler_bg)
        draw.line((0, y1, width, y1), fill=border_col, width=2)
        step = px_per_unit / float(subdivisions)
        for i in range(int(width / step) + 1):
            tx = round(i * step)
            if i % subdivisions == 0:
                tlen = int(ruler_depth * 0.72)
                lw = 3
            elif subdivisions >= 4 and i % (subdivisions // 2) == 0:
                tlen = int(ruler_depth * 0.48)
                lw = 2
            else:
                tlen = int(ruler_depth * 0.25)
                lw = 1
            draw.line((tx, y1 - tlen, tx, y1), fill=tick_col, width=lw)
    elif edge == "left":
        x1 = ruler_depth
        draw.rectangle((0, 0, x1, height), fill=ruler_bg)
        draw.line((x1, 0, x1, height), fill=border_col, width=2)
        step = px_per_unit / float(subdivisions)
        for i in range(int(height / step) + 1):
            ty = round(i * step)
            if i % subdivisions == 0:
                tlen = int(ruler_depth * 0.72)
                lw = 3
            elif subdivisions >= 4 and i % (subdivisions // 2) == 0:
                tlen = int(ruler_depth * 0.48)
                lw = 2
            else:
                tlen = int(ruler_depth * 0.25)
                lw = 1
            draw.line((x1 - tlen, ty, x1, ty), fill=tick_col, width=lw)
    else:  # right
        x0 = width - ruler_depth
        draw.rectangle((x0, 0, width, height), fill=ruler_bg)
        draw.line((x0, 0, x0, height), fill=border_col, width=2)
        step = px_per_unit / float(subdivisions)
        for i in range(int(height / step) + 1):
            ty = round(i * step)
            if i % subdivisions == 0:
                tlen = int(ruler_depth * 0.72)
                lw = 3
            elif subdivisions >= 4 and i % (subdivisions // 2) == 0:
                tlen = int(ruler_depth * 0.48)
                lw = 2
            else:
                tlen = int(ruler_depth * 0.25)
                lw = 1
            draw.line((x0, ty, x0 + tlen, ty), fill=tick_col, width=lw)

    return img


@pytest.mark.parametrize("edge", ["bottom", "top", "left", "right"])
def test_detect_imperial_ruler_on_all_four_edges(edge: RulerEdge) -> None:
    img = _make_fabric_with_ruler(
        width=800,
        height=720,
        edge=edge,
        px_per_unit=100,
        subdivisions=8,
        ruler_depth=76,
    )
    res = detect_ruler_in_image(img, square_crop=True)
    assert res is not None
    assert res.edge == edge
    assert res.unit == "in"
    assert res.px_per_in == pytest.approx(100.0, rel=0.05)
    assert len(res.tick_positions_px) >= 6

    # Fabric crop must exclude the ruler strip entirely
    fx, fy, fw, fh = res.fabric_crop_norm
    rx, ry, rw, rh = res.ruler_box_norm
    if edge == "bottom":
        assert fy + fh <= ry + 1e-6
    elif edge == "top":
        assert fy >= ry + rh - 1e-6
    elif edge == "left":
        assert fx >= rx + rw - 1e-6
    else:
        assert fx + fw <= rx + 1e-6


def test_detect_metric_ruler_and_dark_mat_ruler() -> None:
    # Metric ruler: 40 px per cm -> 101.6 px/in, 10 subdivisions (1mm ticks)
    metric_img = _make_fabric_with_ruler(
        width=800,
        height=640,
        edge="bottom",
        px_per_unit=40,
        subdivisions=10,
        ruler_depth=68,
    )
    m_res = detect_ruler_in_image(metric_img, square_crop=False)
    assert m_res is not None
    assert m_res.edge == "bottom"
    assert m_res.unit == "cm"
    assert m_res.px_per_major_unit == pytest.approx(40.0, rel=0.05)
    assert m_res.px_per_in == pytest.approx(40.0 * 2.54, rel=0.05)

    # Dark cutting mat with white ticks
    dark_img = _make_fabric_with_ruler(
        width=760,
        height=640,
        edge="top",
        px_per_unit=96,
        subdivisions=4,
        ruler_depth=70,
        dark_ruler=True,
    )
    d_res = detect_ruler_in_image(dark_img, square_crop=True)
    assert d_res is not None
    assert d_res.edge == "top"
    assert d_res.unit == "in"
    assert d_res.px_per_in == pytest.approx(96.0, rel=0.05)


def test_detect_ruler_rejects_plain_and_striped_fabrics() -> None:
    solid = Image.new("RGB", (600, 600), (140, 60, 80))
    assert detect_ruler_in_image(solid) is None

    # Full-width uniform striped fabric (no ruler) should not trigger false detection
    striped = Image.new("RGB", (640, 640), (240, 236, 225))
    draw = ImageDraw.Draw(striped)
    for x in range(0, 640, 32):
        draw.rectangle((x, 0, x + 8, 640), fill=(35, 65, 110))
    assert detect_ruler_in_image(striped) is None


def test_crop_norm_excluding_ruler_segment() -> None:
    # Bottom edge horizontal segment
    cx, cy, cw, ch = crop_norm_excluding_ruler_segment(
        800, 600, (100.0, 540.0), (500.0, 540.0), square_crop=True
    )
    assert cy + ch <= 540.0 / 600.0
    assert round(cw * 800) == round(ch * 600)

    # Left edge vertical segment (freeform)
    lx, ly, lw, lh = crop_norm_excluding_ruler_segment(
        800, 600, (60.0, 80.0), (60.0, 480.0), square_crop=False
    )
    assert lx >= 60.0 / 800.0
    assert ly == 0.0 and lh == 1.0
