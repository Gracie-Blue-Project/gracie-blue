from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)

from gracie_blue.geometry.applique_motif import piece_polygon_points
from gracie_blue.models import AppliqueMotif, Block, Fabric, FPPPattern, block_boundary_polygon
from gracie_blue.ui.textures import build_fabric_brush, load_swatch_pixmap

DEFAULT_SLOT_COLORS: tuple[str, ...] = (
    "#2B4C7E",  # Slot 1: Indigo
    "#F7F7F4",  # Slot 2: Snow
    "#C88A2B",  # Slot 3: Ochre
    "#7A9A7E",  # Slot 4: Sage
    "#C45B43",  # Slot 5: Terracotta
    "#6B8299",  # Slot 6: Slate
)

EXTENDED_SLOT_COLORS: tuple[str, ...] = (
    "#15803D",  # 7 - Forest
    "#9333EA",  # 8 - Violet
    "#E11D48",  # 9 - Crimson
    "#0284C7",  # 10 - Azure
    "#CA8A04",  # 11 - Mustard
    "#0D9488",  # 12 - Teal
    "#EA580C",  # 13 - Tangerine
    "#4F46E5",  # 14 - Cobalt
    "#65A30D",  # 15 - Olive
    "#BE185D",  # 16 - Berry
    "#334155",  # 17 - Charcoal
    "#D97706",  # 18 - Marigold
)

ALL_SLOT_COLORS: tuple[str, ...] = DEFAULT_SLOT_COLORS + EXTENDED_SLOT_COLORS

UI_ICON_NAMES: tuple[str, ...] = (
    "arrow_up",
    "arrow_down",
    "plus",
    "minus",
    "trash",
    "edit",
    "rename",
    "star_outline",
    "star_filled",
    "grid_view",
    "list_view",
    "stash",
    "batch_folder",
    "folder",
    "undo",
    "redo",
    "clear",
    "copy",
    "paste",
    "save_block",
    "randomize",
    "zoom_in",
    "zoom_out",
    "zoom_fit",
    "rotate_cw",
    "flip_h",
    "flip_v",
    "draw_seam",
    "draw_curve",
    "stamp_unit",
    "paint_slot",
    "erase",
    "add_layer",
    "edit_nodes",
)


def slot_preview_color(color_slot: int) -> QColor:
    index = (max(1, color_slot) - 1) % len(ALL_SLOT_COLORS)
    return QColor(ALL_SLOT_COLORS[index])


def render_block_icon(
    block: Block,
    size: int = 48,
    *,
    slot_fabrics: dict[int, Fabric] | None = None,
) -> QIcon:
    """Render a crisp vector thumbnail of a Block's normalized patches.

    When ``slot_fabrics`` is supplied, patches are filled using those exact fabrics
    (including patterned prints) instead of the default slot preview palette.
    """
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    margin = 3.0
    avail = float(size) - (2.0 * margin)
    ratio = max(0.2, min(5.0, block.aspect_ratio))
    if ratio >= 1.0:
        draw_w = avail
        draw_h = avail / ratio
    else:
        draw_h = avail
        draw_w = avail * ratio
    ox = (float(size) - draw_w) / 2.0
    oy = (float(size) - draw_h) / 2.0

    seam_pen = QPen(QColor("#2F343A"), 1.0)
    seam_pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    painter.setPen(seam_pen)

    upi = max(2.0, max(draw_w, draw_h) / 12.0)
    for patch in block.patches:
        polygon = QPolygonF(
            [QPointF(ox + x * draw_w, oy + y * draw_h) for x, y in patch.points]
        )
        fab = slot_fabrics.get(patch.color_slot) if slot_fabrics else None
        if fab is not None:
            brush = build_fabric_brush(
                fab,
                units_per_inch=upi,
                offset_x=ox,
                offset_y=oy,
            )
        else:
            spec = block.slot_specs.get(patch.color_slot)
            if spec is not None and spec.default_hex:
                brush = QBrush(QColor(spec.default_hex))
            else:
                brush = QBrush(slot_preview_color(patch.color_slot))
        painter.setBrush(brush)
        painter.drawPolygon(polygon)

    border_pen = QPen(QColor("#22262B"), 1.2)
    painter.setPen(border_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if block.is_polygon_block:
        bpoly = QPolygonF(
            [
                QPointF(ox + x * draw_w, oy + y * draw_h)
                for x, y in block_boundary_polygon(block.geometry_family)
            ]
        )
        painter.drawPolygon(bpoly)
    else:
        painter.drawRect(QRectF(ox, oy, draw_w, draw_h))

    painter.end()
    return QIcon(pixmap)


def render_fpp_pattern_icon(pattern: FPPPattern, size: int = 48) -> QIcon:
    """Render a crisp vector thumbnail of an FPPPattern showing pieces and section boundaries."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    margin = 3.0
    avail = float(size) - (2.0 * margin)
    aspect = pattern.width_in / max(0.1, pattern.height_in)
    if aspect >= 1.0:
        draw_w = avail
        draw_h = avail / aspect
    else:
        draw_h = avail
        draw_w = avail * aspect
    ox = margin + (avail - draw_w) * 0.5
    oy = margin + (avail - draw_h) * 0.5

    seam_pen = QPen(QColor("#2F343A"), 0.9)
    seam_pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    painter.setPen(seam_pen)

    for sec in pattern.sections:
        for piece in sec.pieces:
            polygon = QPolygonF(
                [QPointF(ox + x * draw_w, oy + y * draw_h) for x, y in piece.points]
            )
            painter.setBrush(QBrush(slot_preview_color(piece.color_slot)))
            painter.drawPolygon(polygon)

    # Outer border + subtle section badge
    painter.setPen(QPen(QColor("#1D4ED8"), 1.3))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(QRectF(ox, oy, draw_w, draw_h))

    painter.end()
    return QIcon(pixmap)


def render_fabric_icon(fabric: Fabric, size: int = 32) -> QIcon:
    """Render a fabric color or image swatch thumbnail."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    margin = 2.0
    rect = QRectF(margin, margin, float(size) - 2.0 * margin, float(size) - 2.0 * margin)

    clip_path = QPainterPath()
    clip_path.addRoundedRect(rect, 4.0, 4.0)

    swatch_pixmap = load_swatch_pixmap(fabric.image_path)
    if swatch_pixmap is not None:
        painter.save()
        painter.setClipPath(clip_path)
        scaled = swatch_pixmap.scaled(
            int(rect.width()),
            int(rect.height()),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        sx = max(0, (scaled.width() - int(rect.width())) // 2)
        sy = max(0, (scaled.height() - int(rect.height())) // 2)
        painter.drawPixmap(
            rect.toRect(),
            scaled,
            QRectF(sx, sy, rect.width(), rect.height()).toRect(),
        )
        painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#3A3D40"), 1.2))
        painter.drawRoundedRect(rect, 4.0, 4.0)
    else:
        color = QColor(fabric.color_hex)
        if not color.isValid():
            color = QColor("#CCCCCC")
        painter.setBrush(QBrush(color))
        painter.setPen(QPen(QColor("#3A3D40"), 1.2))
        painter.drawRoundedRect(rect, 4.0, 4.0)

    painter.end()
    return QIcon(pixmap)


def render_tool_icon(
    tool_name: str,
    size: int = 24,
    *,
    dark_mode: bool = False,
) -> QIcon:
    """Render clean vector icons for the main floatable Tools toolbar."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    s = float(size)
    fg = QColor("#F9FAFB" if dark_mode else "#1F2937")
    accent_color = QColor("#60A5FA" if dark_mode else "#2563EB")
    stroke = QPen(fg, 1.6)
    stroke.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    stroke.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(stroke)

    if tool_name == "place_block":
        m = s * 0.16
        w = s - 2.0 * m
        tri1 = QPolygonF([QPointF(m, m), QPointF(m + w, m), QPointF(m, m + w)])
        tri2 = QPolygonF([QPointF(m + w, m), QPointF(m + w, m + w), QPointF(m, m + w)])
        painter.setBrush(QBrush(QColor("#3B82F6" if dark_mode else "#2B4C7E")))
        painter.drawPolygon(tri1)
        painter.setBrush(QBrush(QColor("#F7F7F4")))
        painter.drawPolygon(tri2)
    elif tool_name == "rotate":
        m = s * 0.20
        rect = QRectF(m, m, s - 2 * m, s - 2 * m)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(rect, 35 * 16, 275 * 16)
        ax, ay = s * 0.77, s * 0.30
        arrow = QPolygonF(
            [
                QPointF(ax, ay),
                QPointF(ax - s * 0.18, ay - s * 0.04),
                QPointF(ax - s * 0.04, ay - s * 0.18),
            ]
        )
        painter.setBrush(QBrush(fg))
        painter.drawPolygon(arrow)
    elif tool_name == "recolor":
        drop = QPainterPath()
        drop.moveTo(s * 0.50, s * 0.14)
        drop.cubicTo(s * 0.76, s * 0.48, s * 0.80, s * 0.82, s * 0.50, s * 0.86)
        drop.cubicTo(s * 0.20, s * 0.82, s * 0.24, s * 0.48, s * 0.50, s * 0.14)
        painter.setBrush(QBrush(QColor("#E06D53" if dark_mode else "#C45B43")))
        painter.drawPath(drop)
    elif tool_name == "clear_cell":
        m = s * 0.18
        painter.setBrush(QBrush(QColor("#4C1D1D" if dark_mode else "#FEE2E2")))
        painter.drawRoundedRect(QRectF(m, m, s - 2 * m, s - 2 * m), 3.0, 3.0)
        x_pen = QPen(QColor("#F87171" if dark_mode else "#B91C1C"), 1.8)
        x_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(x_pen)
        p0, p1 = s * 0.33, s * 0.67
        painter.drawLine(QPointF(p0, p0), QPointF(p1, p1))
        painter.drawLine(QPointF(p1, p0), QPointF(p0, p1))
    elif tool_name == "select_cells":
        pointer = QPolygonF(
            [
                QPointF(s * 0.24, s * 0.14),
                QPointF(s * 0.24, s * 0.78),
                QPointF(s * 0.41, s * 0.62),
                QPointF(s * 0.54, s * 0.86),
                QPointF(s * 0.65, s * 0.80),
                QPointF(s * 0.52, s * 0.56),
                QPointF(s * 0.76, s * 0.56),
            ]
        )
        ptr_pen = QPen(fg, 1.5)
        ptr_pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        painter.setPen(ptr_pen)
        painter.setBrush(QBrush(fg))
        painter.drawPolygon(pointer)
    elif tool_name == "design_block":
        m = s * 0.16
        w = s - 2 * m
        painter.setBrush(QBrush(QColor("#1E3A5F" if dark_mode else "#EFF6FF")))
        painter.drawRect(QRectF(m, m, w, w))
        painter.drawLine(QPointF(m + w / 2, m), QPointF(m + w / 2, m + w))
        painter.drawLine(QPointF(m, m + w / 2), QPointF(m + w, m + w / 2))
        accent = QPen(accent_color, 2.0)
        painter.setPen(accent)
        painter.drawLine(QPointF(m, m), QPointF(m + w, m + w))
    elif tool_name == "add_border":
        m1, m2 = s * 0.14, s * 0.34
        painter.setBrush(QBrush(QColor("#D99B38" if dark_mode else "#C88A2B")))
        painter.drawRect(QRectF(m1, m1, s - 2 * m1, s - 2 * m1))
        painter.setBrush(QBrush(QColor("#262930" if dark_mode else "#FFFFFF")))
        painter.drawRect(QRectF(m2, m2, s - 2 * m2, s - 2 * m2))
    elif tool_name == "draw_freeform":
        poly = QPolygonF(
            [
                QPointF(s * 0.50, s * 0.14),
                QPointF(s * 0.84, s * 0.42),
                QPointF(s * 0.70, s * 0.84),
                QPointF(s * 0.24, s * 0.80),
                QPointF(s * 0.18, s * 0.38),
            ]
        )
        painter.setBrush(QBrush(QColor("#7A9A7E")))
        painter.drawPolygon(poly)
        dot_pen = QPen(accent_color, 1.2)
        painter.setPen(dot_pen)
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        for pt in poly:
            painter.drawEllipse(pt, 1.8, 1.8)
    elif tool_name == "eyedropper":
        tip = QPolygonF(
            [
                QPointF(s * 0.16, s * 0.84),
                QPointF(s * 0.28, s * 0.58),
                QPointF(s * 0.60, s * 0.26),
                QPointF(s * 0.74, s * 0.40),
                QPointF(s * 0.42, s * 0.72),
            ]
        )
        painter.setBrush(QBrush(QColor("#60A5FA" if dark_mode else "#DBEAFE")))
        painter.drawPolygon(tip)
        bulb = QPolygonF(
            [
                QPointF(s * 0.56, s * 0.22),
                QPointF(s * 0.74, s * 0.12),
                QPointF(s * 0.88, s * 0.26),
                QPointF(s * 0.78, s * 0.44),
            ]
        )
        painter.setBrush(QBrush(fg))
        painter.drawPolygon(bulb)
    elif tool_name == "pan":
        # Friendly open-hand silhouette for panning the quilt canvas
        hand = QPainterPath()
        # Thumb on left
        hand.moveTo(s * 0.24, s * 0.56)
        hand.cubicTo(s * 0.14, s * 0.48, s * 0.16, s * 0.38, s * 0.25, s * 0.42)
        hand.lineTo(s * 0.34, s * 0.50)
        # Index finger
        hand.lineTo(s * 0.34, s * 0.22)
        hand.cubicTo(s * 0.34, s * 0.16, s * 0.43, s * 0.16, s * 0.43, s * 0.22)
        hand.lineTo(s * 0.43, s * 0.44)
        # Middle finger
        hand.lineTo(s * 0.46, s * 0.17)
        hand.cubicTo(s * 0.46, s * 0.11, s * 0.55, s * 0.11, s * 0.55, s * 0.17)
        hand.lineTo(s * 0.55, s * 0.44)
        # Ring finger
        hand.lineTo(s * 0.58, s * 0.21)
        hand.cubicTo(s * 0.58, s * 0.15, s * 0.67, s * 0.15, s * 0.67, s * 0.21)
        hand.lineTo(s * 0.67, s * 0.46)
        # Pinky finger
        hand.lineTo(s * 0.70, s * 0.30)
        hand.cubicTo(s * 0.70, s * 0.25, s * 0.78, s * 0.25, s * 0.78, s * 0.30)
        hand.lineTo(s * 0.78, s * 0.60)
        # Palm base
        hand.cubicTo(s * 0.78, s * 0.80, s * 0.66, s * 0.86, s * 0.50, s * 0.86)
        hand.cubicTo(s * 0.35, s * 0.86, s * 0.28, s * 0.74, s * 0.24, s * 0.56)
        hand.closeSubpath()
        painter.setBrush(QBrush(QColor("#374151" if dark_mode else "#F3F4F6")))
        painter.drawPath(hand)
    elif tool_name == "measure":
        # Angled amber quilting ruler / tape measure with crisp tick marks
        ruler = QPolygonF(
            [
                QPointF(s * 0.14, s * 0.66),
                QPointF(s * 0.66, s * 0.14),
                QPointF(s * 0.86, s * 0.34),
                QPointF(s * 0.34, s * 0.86),
            ]
        )
        painter.setBrush(QBrush(QColor("#F59E0B" if dark_mode else "#FBBF24")))
        painter.drawPolygon(ruler)
        tick_pen = QPen(QColor("#111827"), 1.35)
        tick_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(tick_pen)
        for i in range(1, 5):
            t = i / 5.0
            bx = s * (0.14 + 0.52 * t)
            by = s * (0.66 - 0.52 * t)
            tick_len = s * (0.11 if i % 2 == 0 else 0.07)
            painter.drawLine(QPointF(bx, by), QPointF(bx + tick_len, by + tick_len))
    elif tool_name == "fussy_cut":
        # Framing viewfinder corners + centered motif diamond
        bracket_pen = QPen(accent_color, 2.0)
        bracket_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        bracket_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(bracket_pen)
        m, arm = s * 0.16, s * 0.22
        x1, y1 = s - m, s - m
        # Top-left
        painter.drawLine(QPointF(m, m + arm), QPointF(m, m))
        painter.drawLine(QPointF(m, m), QPointF(m + arm, m))
        # Top-right
        painter.drawLine(QPointF(x1 - arm, m), QPointF(x1, m))
        painter.drawLine(QPointF(x1, m), QPointF(x1, m + arm))
        # Bottom-right
        painter.drawLine(QPointF(x1, y1 - arm), QPointF(x1, y1))
        painter.drawLine(QPointF(x1, y1), QPointF(x1 - arm, y1))
        # Bottom-left
        painter.drawLine(QPointF(m + arm, y1), QPointF(m, y1))
        painter.drawLine(QPointF(m, y1), QPointF(m, y1 - arm))
        # Center fabric motif diamond
        painter.setPen(QPen(fg, 1.3))
        painter.setBrush(QBrush(QColor("#E06D53" if dark_mode else "#C45B43")))
        diamond = QPolygonF(
            [
                QPointF(s * 0.50, s * 0.30),
                QPointF(s * 0.70, s * 0.50),
                QPointF(s * 0.50, s * 0.70),
                QPointF(s * 0.30, s * 0.50),
            ]
        )
        painter.drawPolygon(diamond)
    elif tool_name == "seams":
        # Crisp stitched quilt seams icon (square frame + dashed internal seam cross)
        m = s * 0.16
        w = s - 2 * m
        painter.setBrush(QBrush(QColor("#2D333B" if dark_mode else "#F8FAFC")))
        painter.drawRect(QRectF(m, m, w, w))
        seam_pen = QPen(accent_color, 1.7, Qt.PenStyle.DashLine)
        seam_pen.setDashPattern([2.4, 2.2])
        seam_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(seam_pen)
        painter.drawLine(QPointF(s * 0.50, m + 1.5), QPointF(s * 0.50, m + w - 1.5))
        painter.drawLine(QPointF(m + 1.5, s * 0.50), QPointF(m + w - 1.5, s * 0.50))
    elif tool_name == "grayscale":
        # Half-filled contrast circle (classic light/dark value-check icon)
        m = s * 0.16
        rect = QRectF(m, m, s - 2 * m, s - 2 * m)
        painter.setBrush(QBrush(QColor("#F9FAFB")))
        painter.drawEllipse(rect)
        clip_path = QPainterPath()
        clip_path.addEllipse(rect)
        painter.save()
        painter.setClipPath(clip_path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#1F2937")))
        painter.drawRect(QRectF(s * 0.50, m, s * 0.50, s - 2 * m))
        painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(stroke)
        painter.drawEllipse(rect)
    elif tool_name == "yardage":
        # Folded fabric bolt + cutting ruler card
        bolt = QRectF(s * 0.16, s * 0.22, s * 0.52, s * 0.60)
        painter.setBrush(QBrush(QColor("#3B82F6" if dark_mode else "#2B4C7E")))
        painter.drawRoundedRect(bolt, 2.5, 2.5)
        fold = QRectF(s * 0.24, s * 0.30, s * 0.36, s * 0.44)
        painter.setBrush(QBrush(QColor("#93C5FD" if dark_mode else "#DBEAFE")))
        painter.drawRect(fold)
        # Vertical amber measuring strip on right
        strip = QRectF(s * 0.68, s * 0.16, s * 0.18, s * 0.68)
        painter.setBrush(QBrush(QColor("#F59E0B" if dark_mode else "#FBBF24")))
        painter.drawRoundedRect(strip, 1.5, 1.5)
        tick_pen = QPen(QColor("#111827"), 1.2)
        painter.setPen(tick_pen)
        for y_frac in (0.30, 0.44, 0.58, 0.72):
            painter.drawLine(
                QPointF(s * 0.69, s * y_frac),
                QPointF(s * 0.78, s * y_frac),
            )
    elif tool_name == "fpp_designer":
        # Foundation paper-piecing block split into angled numbered wedges
        m = s * 0.15
        w = s - 2 * m
        rect = QRectF(m, m, w, w)
        painter.setBrush(QBrush(QColor("#1E3A5F" if dark_mode else "#EFF6FF")))
        painter.drawRoundedRect(rect, 2.0, 2.0)
        accent_poly = QPolygonF(
            [
                QPointF(m, m + w),
                QPointF(m + w * 0.55, m),
                QPointF(m + w, m + w * 0.45),
            ]
        )
        painter.setBrush(QBrush(QColor("#38BDF8" if dark_mode else "#2563EB")))
        painter.drawPolygon(accent_poly)
        painter.setBrush(QBrush(QColor("#F59E0B" if dark_mode else "#FBBF24")))
        corner_tri = QPolygonF(
            [
                QPointF(m, m),
                QPointF(m + w * 0.55, m),
                QPointF(m, m + w),
            ]
        )
        painter.drawPolygon(corner_tri)
        painter.setPen(QPen(fg, 1.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(QPointF(m, m + w), QPointF(m + w * 0.55, m))
        painter.drawLine(QPointF(m + w * 0.28, m + w * 0.50), QPointF(m + w, m + w * 0.45))
        painter.drawRoundedRect(rect, 2.0, 2.0)
    elif tool_name == "photo_quilt":
        # Framed photo transitioning into quilt mosaic squares
        m = s * 0.14
        w = s - 2 * m
        frame = QRectF(m, m, w, w)
        painter.setBrush(QBrush(QColor("#1F2937" if dark_mode else "#F8FAFC")))
        painter.drawRoundedRect(frame, 2.5, 2.5)
        half = w * 0.5
        tiles = (
            (m, m, "#60A5FA" if dark_mode else "#3B82F6"),
            (m + half, m, "#34D399" if dark_mode else "#10B981"),
            (m, m + half, "#FBBF24" if dark_mode else "#F59E0B"),
            (m + half, m + half, "#F472B6" if dark_mode else "#EC4899"),
        )
        painter.setPen(QPen(fg, 1.1))
        for tx, ty, col in tiles:
            painter.setBrush(QBrush(QColor(col)))
            painter.drawRect(QRectF(tx, ty, half, half))
        # Sun/landscape motif circle on top-left
        painter.setBrush(QBrush(QColor("#FEF08A")))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(m + half * 0.5, m + half * 0.5), s * 0.09, s * 0.09)
    elif tool_name == "stash_planner":
        # Stacked colorful fabric bolts with check accent
        colors = ("#3B82F6", "#10B981", "#F59E0B")
        for idx, hx in enumerate(colors):
            y = s * (0.20 + idx * 0.22)
            bar = QRectF(s * 0.14, y, s * 0.56, s * 0.17)
            painter.setBrush(QBrush(QColor(hx)))
            painter.drawRoundedRect(bar, 2.0, 2.0)
        # Checkmark badge on right
        badge_c = QPointF(s * 0.74, s * 0.66)
        painter.setBrush(QBrush(QColor("#22C55E" if dark_mode else "#16A34A")))
        painter.drawEllipse(badge_c, s * 0.16, s * 0.16)
        chk = QPen(QColor("#FFFFFF"), 1.7)
        chk.setCapStyle(Qt.PenCapStyle.RoundCap)
        chk.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(chk)
        painter.drawLine(QPointF(s * 0.67, s * 0.66), QPointF(s * 0.72, s * 0.72))
        painter.drawLine(QPointF(s * 0.72, s * 0.72), QPointF(s * 0.81, s * 0.60))
    elif tool_name == "hero_palette":
        # Palette swatch wheel / 4 harmonious circles around hero swatch
        swatch_cols = ("#EF4444", "#F59E0B", "#10B981", "#3B82F6")
        positions = (
            (s * 0.34, s * 0.32),
            (s * 0.66, s * 0.32),
            (s * 0.34, s * 0.66),
            (s * 0.66, s * 0.66),
        )
        for (px, py), hx in zip(positions, swatch_cols, strict=True):
            painter.setBrush(QBrush(QColor(hx)))
            painter.drawEllipse(QPointF(px, py), s * 0.16, s * 0.16)
        painter.setBrush(QBrush(QColor("#FFFFFF" if not dark_mode else "#111827")))
        painter.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.12, s * 0.12)
    elif tool_name == "colorways":
        # Overlapping fabric colorway cards
        c1 = QRectF(s * 0.14, s * 0.16, s * 0.44, s * 0.54)
        c2 = QRectF(s * 0.28, s * 0.24, s * 0.44, s * 0.54)
        c3 = QRectF(s * 0.42, s * 0.32, s * 0.44, s * 0.54)
        painter.setBrush(QBrush(QColor("#6366F1")))
        painter.drawRoundedRect(c1, 2.0, 2.0)
        painter.setBrush(QBrush(QColor("#EC4899")))
        painter.drawRoundedRect(c2, 2.0, 2.0)
        painter.setBrush(QBrush(QColor("#14B8A6")))
        painter.drawRoundedRect(c3, 2.0, 2.0)
    elif tool_name == "fabric_manager":
        # Crisp fanned swatch deck (indigo, terracotta, ochre, sage)
        cards = (
            (QRectF(s * 0.14, s * 0.24, s * 0.38, s * 0.54), -10.0, "#2B4C7E"),
            (QRectF(s * 0.28, s * 0.20, s * 0.38, s * 0.54), 0.0, "#C45B43"),
            (QRectF(s * 0.44, s * 0.24, s * 0.38, s * 0.54), 10.0, "#C88A2B"),
        )
        for rect, angle, hx in cards:
            painter.save()
            c = rect.center()
            painter.translate(c)
            painter.rotate(angle)
            painter.translate(-c)
            painter.setBrush(QBrush(QColor(hx)))
            painter.drawRoundedRect(rect, 2.2, 2.2)
            painter.restore()
        # Small sage swatch badge at bottom-right
        badge = QRectF(s * 0.56, s * 0.58, s * 0.28, s * 0.26)
        painter.setBrush(QBrush(QColor("#7A9A7E")))
        painter.drawRoundedRect(badge, 2.0, 2.0)
    elif tool_name == "motif_designer":
        # Stylized appliqué leaf/petal silhouette with curved stem & accent dot
        stem = QPainterPath()
        stem.moveTo(s * 0.22, s * 0.84)
        stem.quadTo(s * 0.36, s * 0.62, s * 0.54, s * 0.52)
        stem_pen = QPen(fg, max(1.6, s * 0.085))
        stem_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(stem_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(stem)

        leaf = QPainterPath()
        leaf.moveTo(s * 0.26, s * 0.72)
        leaf.cubicTo(s * 0.22, s * 0.34, s * 0.54, s * 0.16, s * 0.82, s * 0.18)
        leaf.cubicTo(s * 0.84, s * 0.48, s * 0.64, s * 0.76, s * 0.26, s * 0.72)
        leaf.closeSubpath()
        painter.setPen(QPen(fg, max(1.3, s * 0.075)))
        painter.setBrush(
            QBrush(QColor(accent_color.red(), accent_color.green(), accent_color.blue(), 195))
        )
        painter.drawPath(leaf)

        # Delicate inner vein
        vein = QPainterPath()
        vein.moveTo(s * 0.34, s * 0.66)
        vein.quadTo(s * 0.54, s * 0.46, s * 0.74, s * 0.26)
        painter.setPen(QPen(QColor(fg.red(), fg.green(), fg.blue(), 160), max(1.0, s * 0.045)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(vein)

        # Small blossom accent dot
        painter.setPen(QPen(fg, max(1.0, s * 0.055)))
        painter.setBrush(QBrush(QColor("#F4A261")))
        painter.drawEllipse(QPointF(s * 0.28, s * 0.32), s * 0.11, s * 0.11)

    painter.end()
    return QIcon(pixmap)


def _star_polygon(cx: float, cy: float, outer_r: float, inner_r: float) -> QPolygonF:
    pts: list[QPointF] = []
    for i in range(10):
        angle = -math.pi / 2.0 + i * (math.pi / 5.0)
        r = outer_r if i % 2 == 0 else inner_r
        pts.append(QPointF(cx + r * math.cos(angle), cy + r * math.sin(angle)))
    return QPolygonF(pts)


def _render_ui_pixmap(
    name: str,
    *,
    size: int = 18,
    dark_mode: bool = False,
    color: str | None = None,
    muted: bool = False,
) -> QPixmap:
    """Render a single pixmap for a studio UI icon (normal or disabled/muted state)."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    s = float(size)

    if muted:
        fg = QColor("#8B94A6" if dark_mode else "#9CA3AF")
        accent = QColor("#6B82A8" if dark_mode else "#93A8C8")
        danger = QColor("#A66F74" if dark_mode else "#C98F94")
        gold = QColor("#A89260" if dark_mode else "#C2AE7E")
    else:
        fg = QColor(color) if color else QColor("#F9FAFB" if dark_mode else "#1F2937")
        accent = QColor("#60A5FA" if dark_mode else "#2563EB")
        danger = QColor("#F87171" if dark_mode else "#DC2626")
        gold = QColor("#FBBF24" if dark_mode else "#D97706")

    pen = QPen(fg, max(1.55, s * 0.098))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if name == "arrow_up":
        # Bold, unmistakable upward arrow with shaft + crisp head
        shaft = QPen(fg, max(1.9, s * 0.115))
        shaft.setCapStyle(Qt.PenCapStyle.RoundCap)
        shaft.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(shaft)
        painter.drawLine(QPointF(s * 0.50, s * 0.82), QPointF(s * 0.50, s * 0.22))
        head = QPolygonF(
            [
                QPointF(s * 0.22, s * 0.46),
                QPointF(s * 0.50, s * 0.18),
                QPointF(s * 0.78, s * 0.46),
            ]
        )
        painter.drawPolyline(head)
    elif name == "arrow_down":
        # Bold, unmistakable downward arrow with shaft + crisp head
        shaft = QPen(fg, max(1.9, s * 0.115))
        shaft.setCapStyle(Qt.PenCapStyle.RoundCap)
        shaft.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(shaft)
        painter.drawLine(QPointF(s * 0.50, s * 0.18), QPointF(s * 0.50, s * 0.78))
        head = QPolygonF(
            [
                QPointF(s * 0.22, s * 0.54),
                QPointF(s * 0.50, s * 0.82),
                QPointF(s * 0.78, s * 0.54),
            ]
        )
        painter.drawPolyline(head)
    elif name == "plus":
        thick = QPen(fg, max(1.9, s * 0.115))
        thick.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(thick)
        painter.drawLine(QPointF(s * 0.50, s * 0.20), QPointF(s * 0.50, s * 0.80))
        painter.drawLine(QPointF(s * 0.20, s * 0.50), QPointF(s * 0.80, s * 0.50))
    elif name == "minus":
        thick = QPen(fg, max(1.9, s * 0.115))
        thick.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(thick)
        painter.drawLine(QPointF(s * 0.20, s * 0.50), QPointF(s * 0.80, s * 0.50))
    elif name == "trash":
        tpen = QPen(danger, max(1.4, s * 0.088))
        tpen.setCapStyle(Qt.PenCapStyle.RoundCap)
        tpen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(tpen)
        # Lid & handle
        painter.drawLine(QPointF(s * 0.20, s * 0.28), QPointF(s * 0.80, s * 0.28))
        painter.drawLine(QPointF(s * 0.38, s * 0.28), QPointF(s * 0.42, s * 0.17))
        painter.drawLine(QPointF(s * 0.42, s * 0.17), QPointF(s * 0.58, s * 0.17))
        painter.drawLine(QPointF(s * 0.58, s * 0.17), QPointF(s * 0.62, s * 0.28))
        # Bin body
        body = QPolygonF(
            [
                QPointF(s * 0.27, s * 0.30),
                QPointF(s * 0.32, s * 0.84),
                QPointF(s * 0.68, s * 0.84),
                QPointF(s * 0.73, s * 0.30),
            ]
        )
        painter.drawPolyline(body)
        painter.drawLine(QPointF(s * 0.43, s * 0.42), QPointF(s * 0.44, s * 0.73))
        painter.drawLine(QPointF(s * 0.57, s * 0.42), QPointF(s * 0.56, s * 0.73))
    elif name == "edit":
        pencil = QPolygonF(
            [
                QPointF(s * 0.20, s * 0.80),
                QPointF(s * 0.25, s * 0.60),
                QPointF(s * 0.66, s * 0.19),
                QPointF(s * 0.81, s * 0.34),
                QPointF(s * 0.40, s * 0.75),
            ]
        )
        painter.setBrush(QBrush(QColor(accent.red(), accent.green(), accent.blue(), 45)))
        painter.drawPolygon(pencil)
        painter.drawLine(QPointF(s * 0.57, s * 0.28), QPointF(s * 0.72, s * 0.43))
    elif name == "rename":
        # Rounded text input box + vertical I-beam cursor
        painter.drawRoundedRect(QRectF(s * 0.14, s * 0.28, s * 0.72, s * 0.44), 2.5, 2.5)
        accent_pen = QPen(accent, max(1.6, s * 0.095))
        accent_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(accent_pen)
        painter.drawLine(QPointF(s * 0.62, s * 0.16), QPointF(s * 0.62, s * 0.84))
        painter.drawLine(QPointF(s * 0.54, s * 0.16), QPointF(s * 0.70, s * 0.16))
        painter.drawLine(QPointF(s * 0.54, s * 0.84), QPointF(s * 0.70, s * 0.84))
        painter.setPen(pen)
        painter.drawLine(QPointF(s * 0.25, s * 0.50), QPointF(s * 0.48, s * 0.50))
    elif name == "star_outline":
        star = _star_polygon(s * 0.50, s * 0.52, s * 0.36, s * 0.16)
        painter.drawPolygon(star)
    elif name == "star_filled":
        star = _star_polygon(s * 0.50, s * 0.52, s * 0.36, s * 0.16)
        painter.setPen(QPen(gold, max(1.3, s * 0.08)))
        painter.setBrush(QBrush(QColor("#F59E0B")))
        painter.drawPolygon(star)
    elif name == "grid_view":
        cell = s * 0.28
        gap = s * 0.12
        start = (s - (2 * cell + gap)) * 0.5
        for r in range(2):
            for c in range(2):
                x = start + c * (cell + gap)
                y = start + r * (cell + gap)
                painter.drawRoundedRect(QRectF(x, y, cell, cell), 1.8, 1.8)
    elif name == "list_view":
        for row_y in (0.26, 0.50, 0.74):
            y = s * row_y
            painter.setBrush(QBrush(fg))
            painter.drawRoundedRect(QRectF(s * 0.16, y - s * 0.06, s * 0.13, s * 0.13), 1.0, 1.0)
            painter.drawLine(QPointF(s * 0.38, y), QPointF(s * 0.84, y))
    elif name == "stash":
        # Stacked folded fabric bolts
        fills = (
            QColor("#C45B43"),
            QColor("#C88A2B"),
            QColor("#3B82F6" if dark_mode else "#2B4C7E"),
        )
        for idx, y_frac in enumerate((0.62, 0.41, 0.20)):
            rect = QRectF(s * 0.16, s * y_frac, s * 0.68, s * 0.20)
            painter.setBrush(QBrush(fills[idx]))
            painter.drawRoundedRect(rect, 2.2, 2.2)
    elif name == "folder":
        path = QPainterPath()
        path.moveTo(s * 0.15, s * 0.30)
        path.lineTo(s * 0.15, s * 0.78)
        path.lineTo(s * 0.85, s * 0.78)
        path.lineTo(s * 0.85, s * 0.35)
        path.lineTo(s * 0.50, s * 0.35)
        path.lineTo(s * 0.42, s * 0.24)
        path.lineTo(s * 0.15, s * 0.24)
        path.closeSubpath()
        painter.setBrush(QBrush(QColor(217, 155, 56, 70)))
        painter.drawPath(path)
    elif name == "batch_folder":
        path = QPainterPath()
        path.moveTo(s * 0.14, s * 0.28)
        path.lineTo(s * 0.14, s * 0.76)
        path.lineTo(s * 0.80, s * 0.76)
        path.lineTo(s * 0.80, s * 0.34)
        path.lineTo(s * 0.48, s * 0.34)
        path.lineTo(s * 0.40, s * 0.22)
        path.lineTo(s * 0.14, s * 0.22)
        path.closeSubpath()
        painter.setBrush(QBrush(QColor(accent.red(), accent.green(), accent.blue(), 45)))
        painter.drawPath(path)
        plus_pen = QPen(accent, max(1.6, s * 0.095))
        plus_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(plus_pen)
        painter.drawLine(QPointF(s * 0.47, s * 0.46), QPointF(s * 0.47, s * 0.66))
        painter.drawLine(QPointF(s * 0.37, s * 0.56), QPointF(s * 0.57, s * 0.56))
    elif name == "undo":
        upen = QPen(fg, max(1.85, s * 0.11))
        upen.setCapStyle(Qt.PenCapStyle.RoundCap)
        upen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(upen)
        path = QPainterPath()
        path.moveTo(s * 0.24, s * 0.40)
        path.lineTo(s * 0.60, s * 0.40)
        path.cubicTo(s * 0.84, s * 0.40, s * 0.84, s * 0.76, s * 0.56, s * 0.76)
        path.lineTo(s * 0.36, s * 0.76)
        painter.drawPath(path)
        head = QPolygonF(
            [
                QPointF(s * 0.38, s * 0.24),
                QPointF(s * 0.20, s * 0.40),
                QPointF(s * 0.38, s * 0.56),
            ]
        )
        painter.drawPolyline(head)
    elif name == "redo":
        rpen = QPen(fg, max(1.85, s * 0.11))
        rpen.setCapStyle(Qt.PenCapStyle.RoundCap)
        rpen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(rpen)
        path = QPainterPath()
        path.moveTo(s * 0.76, s * 0.40)
        path.lineTo(s * 0.40, s * 0.40)
        path.cubicTo(s * 0.16, s * 0.40, s * 0.16, s * 0.76, s * 0.44, s * 0.76)
        path.lineTo(s * 0.64, s * 0.76)
        painter.drawPath(path)
        head = QPolygonF(
            [
                QPointF(s * 0.62, s * 0.24),
                QPointF(s * 0.80, s * 0.40),
                QPointF(s * 0.62, s * 0.56),
            ]
        )
        painter.drawPolyline(head)
    elif name == "clear":
        cpen = QPen(fg, max(1.6, s * 0.095))
        cpen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(cpen)
        painter.drawEllipse(QRectF(s * 0.18, s * 0.18, s * 0.64, s * 0.64))
        painter.drawLine(QPointF(s * 0.30, s * 0.30), QPointF(s * 0.70, s * 0.70))
    elif name == "copy":
        painter.drawRoundedRect(QRectF(s * 0.34, s * 0.30, s * 0.48, s * 0.54), 2.0, 2.0)
        back = QPainterPath()
        back.moveTo(s * 0.34, s * 0.68)
        back.lineTo(s * 0.20, s * 0.68)
        back.lineTo(s * 0.20, s * 0.16)
        back.lineTo(s * 0.64, s * 0.16)
        back.lineTo(s * 0.64, s * 0.30)
        painter.drawPath(back)
    elif name == "paste":
        painter.drawRoundedRect(QRectF(s * 0.22, s * 0.24, s * 0.56, s * 0.62), 2.0, 2.0)
        painter.setBrush(QBrush(QColor(accent.red(), accent.green(), accent.blue(), 60)))
        painter.drawRoundedRect(QRectF(s * 0.36, s * 0.14, s * 0.28, s * 0.16), 1.5, 1.5)
        painter.drawLine(QPointF(s * 0.34, s * 0.48), QPointF(s * 0.66, s * 0.48))
        painter.drawLine(QPointF(s * 0.34, s * 0.64), QPointF(s * 0.58, s * 0.64))
    elif name == "save_block":
        m = s * 0.18
        w = s - 2 * m
        painter.setBrush(QBrush(QColor(accent.red(), accent.green(), accent.blue(), 40)))
        painter.drawRoundedRect(QRectF(m, m, w, w), 2.0, 2.0)
        painter.drawLine(QPointF(m, m + w), QPointF(m + w, m))
        painter.drawLine(QPointF(m + w * 0.5, m), QPointF(m + w * 0.5, m + w))
    elif name == "randomize":
        painter.drawRoundedRect(QRectF(s * 0.16, s * 0.16, s * 0.68, s * 0.68), 3.0, 3.0)
        painter.setBrush(QBrush(accent))
        painter.setPen(Qt.PenStyle.NoPen)
        r = max(1.3, s * 0.068)
        for px, py in ((0.34, 0.34), (0.66, 0.34), (0.50, 0.50), (0.34, 0.66), (0.66, 0.66)):
            painter.drawEllipse(QPointF(s * px, s * py), r, r)
    elif name == "zoom_in":
        painter.drawEllipse(QRectF(s * 0.16, s * 0.16, s * 0.52, s * 0.52))
        painter.drawLine(QPointF(s * 0.61, s * 0.61), QPointF(s * 0.84, s * 0.84))
        painter.drawLine(QPointF(s * 0.42, s * 0.30), QPointF(s * 0.42, s * 0.54))
        painter.drawLine(QPointF(s * 0.30, s * 0.42), QPointF(s * 0.54, s * 0.42))
    elif name == "zoom_out":
        painter.drawEllipse(QRectF(s * 0.16, s * 0.16, s * 0.52, s * 0.52))
        painter.drawLine(QPointF(s * 0.61, s * 0.61), QPointF(s * 0.84, s * 0.84))
        painter.drawLine(QPointF(s * 0.30, s * 0.42), QPointF(s * 0.54, s * 0.42))
    elif name == "zoom_fit":
        # Four corner frame brackets + small centered quilt square
        b = s * 0.16
        c = s * 0.34
        for x0, x1, y0, y1 in (
            (b, c, b, c),
            (s - b, s - c, b, c),
            (b, c, s - b, s - c),
            (s - b, s - c, s - b, s - c),
        ):
            painter.drawLine(QPointF(x0, y0), QPointF(x1, y0))
            painter.drawLine(QPointF(x0, y0), QPointF(x0, y1))
        painter.setPen(QPen(accent, max(1.3, s * 0.08)))
        painter.setBrush(QBrush(QColor(accent.red(), accent.green(), accent.blue(), 50)))
        painter.drawRect(QRectF(s * 0.36, s * 0.36, s * 0.28, s * 0.28))
    elif name == "rotate_cw":
        m = s * 0.20
        painter.drawArc(QRectF(m, m, s - 2 * m, s - 2 * m), 35 * 16, 275 * 16)
        ax, ay = s * 0.78, s * 0.30
        arrow = QPolygonF(
            [
                QPointF(ax, ay),
                QPointF(ax - s * 0.20, ay - s * 0.04),
                QPointF(ax - s * 0.04, ay - s * 0.20),
            ]
        )
        painter.setBrush(QBrush(fg))
        painter.drawPolygon(arrow)
    elif name == "flip_h":
        dash = QPen(accent, max(1.3, s * 0.08), Qt.PenStyle.DashLine)
        painter.setPen(dash)
        painter.drawLine(QPointF(s * 0.50, s * 0.14), QPointF(s * 0.50, s * 0.86))
        painter.setPen(pen)
        left_tri = QPolygonF(
            [QPointF(s * 0.40, s * 0.26), QPointF(s * 0.16, s * 0.74), QPointF(s * 0.40, s * 0.74)]
        )
        right_tri = QPolygonF(
            [QPointF(s * 0.60, s * 0.26), QPointF(s * 0.84, s * 0.74), QPointF(s * 0.60, s * 0.74)]
        )
        painter.setBrush(QBrush(fg))
        painter.drawPolygon(left_tri)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(right_tri)
    elif name == "flip_v":
        dash = QPen(accent, max(1.3, s * 0.08), Qt.PenStyle.DashLine)
        painter.setPen(dash)
        painter.drawLine(QPointF(s * 0.14, s * 0.50), QPointF(s * 0.86, s * 0.50))
        painter.setPen(pen)
        top_tri = QPolygonF(
            [QPointF(s * 0.26, s * 0.40), QPointF(s * 0.74, s * 0.16), QPointF(s * 0.74, s * 0.40)]
        )
        bot_tri = QPolygonF(
            [QPointF(s * 0.26, s * 0.60), QPointF(s * 0.74, s * 0.84), QPointF(s * 0.74, s * 0.60)]
        )
        painter.setBrush(QBrush(fg))
        painter.drawPolygon(top_tri)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(bot_tri)
    elif name == "draw_seam":
        painter.drawLine(QPointF(s * 0.22, s * 0.78), QPointF(s * 0.78, s * 0.22))
        painter.setBrush(QBrush(accent))
        painter.setPen(QPen(fg, 1.1))
        painter.drawEllipse(QPointF(s * 0.22, s * 0.78), s * 0.09, s * 0.09)
        painter.drawEllipse(QPointF(s * 0.78, s * 0.22), s * 0.09, s * 0.09)
    elif name == "draw_curve":
        path = QPainterPath()
        path.moveTo(s * 0.18, s * 0.76)
        path.quadTo(s * 0.28, s * 0.16, s * 0.82, s * 0.28)
        painter.setPen(QPen(accent, max(1.8, s * 0.10)))
        painter.drawPath(path)
        painter.setBrush(QBrush(fg))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(s * 0.18, s * 0.76), s * 0.08, s * 0.08)
        painter.drawEllipse(QPointF(s * 0.82, s * 0.28), s * 0.08, s * 0.08)
    elif name == "stamp_unit":
        m = s * 0.18
        w = s - 2 * m
        t1 = QPolygonF([QPointF(m, m), QPointF(m + w, m), QPointF(m, m + w)])
        t2 = QPolygonF([QPointF(m + w, m), QPointF(m + w, m + w), QPointF(m, m + w)])
        painter.setBrush(QBrush(accent))
        painter.drawPolygon(t1)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(t2)
    elif name == "paint_slot":
        drop = QPainterPath()
        drop.moveTo(s * 0.50, s * 0.14)
        drop.cubicTo(s * 0.78, s * 0.48, s * 0.82, s * 0.82, s * 0.50, s * 0.86)
        drop.cubicTo(s * 0.18, s * 0.82, s * 0.22, s * 0.48, s * 0.50, s * 0.14)
        painter.setBrush(QBrush(QColor("#E06D53" if dark_mode else "#C45B43")))
        painter.drawPath(drop)
    elif name == "erase":
        body = QPolygonF(
            [
                QPointF(s * 0.18, s * 0.62),
                QPointF(s * 0.54, s * 0.22),
                QPointF(s * 0.82, s * 0.46),
                QPointF(s * 0.48, s * 0.82),
                QPointF(s * 0.28, s * 0.82),
            ]
        )
        painter.setBrush(QBrush(QColor("#FCA5A5" if dark_mode else "#FECACA")))
        painter.drawPolygon(body)
        painter.drawLine(QPointF(s * 0.22, s * 0.82), QPointF(s * 0.82, s * 0.82))
    elif name == "add_layer":
        # Two stacked layer diamonds + crisp plus badge
        top = QPolygonF(
            [
                QPointF(s * 0.46, s * 0.16),
                QPointF(s * 0.80, s * 0.34),
                QPointF(s * 0.46, s * 0.52),
                QPointF(s * 0.12, s * 0.34),
            ]
        )
        painter.setBrush(QBrush(QColor(accent.red(), accent.green(), accent.blue(), 55)))
        painter.drawPolygon(top)
        lower = QPolygonF(
            [
                QPointF(s * 0.14, s * 0.54),
                QPointF(s * 0.46, s * 0.70),
                QPointF(s * 0.62, s * 0.62),
            ]
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolyline(lower)
        plus_pen = QPen(accent, max(1.7, s * 0.10))
        plus_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(plus_pen)
        painter.drawLine(QPointF(s * 0.76, s * 0.60), QPointF(s * 0.76, s * 0.86))
        painter.drawLine(QPointF(s * 0.63, s * 0.73), QPointF(s * 0.89, s * 0.73))
    elif name == "color_map":
        # 3x3 color/value spectrum grid tiles
        palette_hex = (
            "#EF4444", "#F59E0B", "#10B981",
            "#EC4899", "#3B82F6", "#14B8A6",
            "#6B7280", "#1F2937", "#F3F4F6",
        )
        cell = s * 0.21
        gap = s * 0.055
        start = s * 0.135
        idx = 0
        for r in range(3):
            for c in range(3):
                rx = start + c * (cell + gap)
                ry = start + r * (cell + gap)
                painter.setBrush(QBrush(QColor(palette_hex[idx])))
                painter.drawRoundedRect(QRectF(rx, ry, cell, cell), 1.5, 1.5)
                idx += 1
    elif name == "compare":
        # Two side-by-side swatch comparison frames with a center divider
        left_r = QRectF(s * 0.14, s * 0.22, s * 0.30, s * 0.56)
        right_r = QRectF(s * 0.56, s * 0.22, s * 0.30, s * 0.56)
        painter.setBrush(QBrush(QColor("#3B82F6" if dark_mode else "#2B4C7E")))
        painter.drawRoundedRect(left_r, 2.0, 2.0)
        painter.setBrush(QBrush(QColor("#F59E0B" if dark_mode else "#C88A2B")))
        painter.drawRoundedRect(right_r, 2.0, 2.0)
        div_pen = QPen(fg, max(1.5, s * 0.085))
        div_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(div_pen)
        painter.drawLine(QPointF(s * 0.50, s * 0.14), QPointF(s * 0.50, s * 0.86))
    elif name == "cleanup":
        # Converging merge arrows into one clean library bar
        cpen = QPen(fg, max(1.6, s * 0.095))
        cpen.setCapStyle(Qt.PenCapStyle.RoundCap)
        cpen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(cpen)
        painter.drawLine(QPointF(s * 0.20, s * 0.20), QPointF(s * 0.50, s * 0.48))
        painter.drawLine(QPointF(s * 0.80, s * 0.20), QPointF(s * 0.50, s * 0.48))
        painter.drawLine(QPointF(s * 0.50, s * 0.48), QPointF(s * 0.50, s * 0.66))
        painter.setPen(QPen(accent, max(1.6, s * 0.095)))
        painter.setBrush(QBrush(accent))
        painter.drawRoundedRect(QRectF(s * 0.22, s * 0.70, s * 0.56, s * 0.16), 2.0, 2.0)
    elif name == "tags":
        # Angled tag label with pinhole
        tag_poly = QPolygonF(
            [
                QPointF(s * 0.18, s * 0.18),
                QPointF(s * 0.50, s * 0.18),
                QPointF(s * 0.84, s * 0.52),
                QPointF(s * 0.52, s * 0.84),
                QPointF(s * 0.18, s * 0.50),
            ]
        )
        painter.setBrush(QBrush(QColor(accent.red(), accent.green(), accent.blue(), 45)))
        painter.drawPolygon(tag_poly)
        painter.setBrush(QBrush(fg))
        painter.drawEllipse(QPointF(s * 0.34, s * 0.34), s * 0.055, s * 0.055)
    elif name == "export":
        # Tray with upward arrow
        epen = QPen(fg, max(1.6, s * 0.095))
        epen.setCapStyle(Qt.PenCapStyle.RoundCap)
        epen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(epen)
        painter.drawLine(QPointF(s * 0.50, s * 0.60), QPointF(s * 0.50, s * 0.18))
        painter.drawLine(QPointF(s * 0.34, s * 0.34), QPointF(s * 0.50, s * 0.18))
        painter.drawLine(QPointF(s * 0.66, s * 0.34), QPointF(s * 0.50, s * 0.18))
        tray = QPolygonF(
            [
                QPointF(s * 0.18, s * 0.62),
                QPointF(s * 0.18, s * 0.82),
                QPointF(s * 0.82, s * 0.82),
                QPointF(s * 0.82, s * 0.62),
            ]
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolyline(tray)
    elif name == "snapshot":
        # Camera / pinned bookmark frame with shutter dot
        painter.setBrush(QBrush(QColor(accent.red(), accent.green(), accent.blue(), 40)))
        painter.drawRoundedRect(QRectF(s * 0.16, s * 0.28, s * 0.68, s * 0.52), 2.5, 2.5)
        painter.drawPolyline(
            QPolygonF(
                [
                    QPointF(s * 0.34, s * 0.28),
                    QPointF(s * 0.40, s * 0.18),
                    QPointF(s * 0.60, s * 0.18),
                    QPointF(s * 0.66, s * 0.28),
                ]
            )
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(s * 0.50, s * 0.54), s * 0.14, s * 0.14)
    elif name == "revert":
        # Vertical bar + left-pointing step-to-start triangle
        rpen = QPen(fg, max(1.6, s * 0.095))
        rpen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(rpen)
        painter.drawLine(QPointF(s * 0.24, s * 0.24), QPointF(s * 0.24, s * 0.76))
        tri = QPolygonF(
            [
                QPointF(s * 0.76, s * 0.24),
                QPointF(s * 0.36, s * 0.50),
                QPointF(s * 0.76, s * 0.76),
            ]
        )
        painter.setBrush(QBrush(accent))
        painter.drawPolygon(tri)
    elif name == "edit_nodes":
        # Smooth Bezier curve with tangent handle lines, square anchor nodes, round handles
        p0 = QPointF(s * 0.18, s * 0.74)
        c1 = QPointF(s * 0.24, s * 0.22)
        c2 = QPointF(s * 0.76, s * 0.22)
        p3 = QPointF(s * 0.82, s * 0.74)
        hpen = QPen(QColor(fg.red(), fg.green(), fg.blue(), 165), max(1.0, s * 0.055))
        painter.setPen(hpen)
        painter.drawLine(p0, c1)
        painter.drawLine(p3, c2)

        curve = QPainterPath(p0)
        curve.cubicTo(c1, c2, p3)
        cpen = QPen(accent, max(1.7, s * 0.095))
        cpen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(cpen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(curve)

        # Round tangent control points
        painter.setPen(QPen(fg, max(1.0, s * 0.055)))
        painter.setBrush(QBrush(accent))
        hr = max(1.8, s * 0.085)
        painter.drawEllipse(c1, hr, hr)
        painter.drawEllipse(c2, hr, hr)

        # Square anchor nodes
        ns = max(3.6, s * 0.18)
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        painter.setPen(QPen(fg, max(1.1, s * 0.065)))
        painter.drawRect(QRectF(p0.x() - ns / 2.0, p0.y() - ns / 2.0, ns, ns))
        painter.drawRect(QRectF(p3.x() - ns / 2.0, p3.y() - ns / 2.0, ns, ns))

    painter.end()
    return pixmap


def render_ui_icon(
    name: str,
    *,
    size: int = 18,
    dark_mode: bool = False,
    color: str | None = None,
) -> QIcon:
    """Render crisp, theme-aware geometric vector icons with explicit disabled-state legibility."""
    icon = QIcon()
    normal_pm = _render_ui_pixmap(name, size=size, dark_mode=dark_mode, color=color, muted=False)
    disabled_pm = _render_ui_pixmap(name, size=size, dark_mode=dark_mode, color=color, muted=True)
    icon.addPixmap(normal_pm, QIcon.Mode.Normal, QIcon.State.Off)
    icon.addPixmap(normal_pm, QIcon.Mode.Active, QIcon.State.Off)
    icon.addPixmap(normal_pm, QIcon.Mode.Selected, QIcon.State.Off)
    icon.addPixmap(disabled_pm, QIcon.Mode.Disabled, QIcon.State.Off)
    return icon


def render_motif_icon(motif: AppliqueMotif, size: int = 44) -> QIcon:
    """Render a crisp hole-aware vector thumbnail for an AppliqueMotif."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    pad = 3.0
    draw_w = max(8.0, float(size) - 2.0 * pad)
    bg_rect = QRectF(pad, pad, draw_w, draw_w)
    painter.setBrush(QBrush(QColor("#F8FAFC")))
    painter.setPen(QPen(QColor("#CBD5E1"), 1.0))
    painter.drawRoundedRect(bg_rect, 4.0, 4.0)

    stroke = QPen(QColor("#1F2937"), 1.0)
    stroke.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(stroke)

    for piece in sorted(motif.pieces, key=lambda p: p.z_order):
        pts = piece_polygon_points(piece, samples_per_segment=8)
        if len(pts) < 3:
            continue
        spec = motif.slot_specs.get(piece.color_slot)
        if spec is not None and spec.default_hex:
            hex_col = spec.default_hex
        else:
            hex_col = ALL_SLOT_COLORS[(max(1, piece.color_slot) - 1) % len(ALL_SLOT_COLORS)]
        painter.setBrush(QBrush(QColor(hex_col)))
        if piece.holes:
            path = QPainterPath()
            path.setFillRule(Qt.FillRule.OddEvenFill)
            path.addPolygon(
                QPolygonF([QPointF(pad + px * draw_w, pad + py * draw_w) for px, py in pts])
            )
            for ring in piece.holes:
                if len(ring) >= 3:
                    hole_pts = [QPointF(pad + hx * draw_w, pad + hy * draw_w) for hx, hy in ring]
                    path.addPolygon(QPolygonF(hole_pts))
            painter.drawPath(path)
        else:
            painter.drawPolygon(
                QPolygonF([QPointF(pad + px * draw_w, pad + py * draw_w) for px, py in pts])
            )

    painter.end()
    return QIcon(pixmap)
