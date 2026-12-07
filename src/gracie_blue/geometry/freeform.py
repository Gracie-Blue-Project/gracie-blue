from __future__ import annotations

import math
from enum import StrEnum

from gracie_blue.models import Point


class AppliqueShapeKind(StrEnum):
    CIRCLE = "circle"
    STAR = "star"
    HEART = "heart"
    DIAMOND = "diamond"
    LEAF = "leaf"


def applique_shape_points(kind: AppliqueShapeKind, *, size_in: float = 8.0) -> list[Point]:
    """Generate centered local-inch polygon vertices for classic quilting appliqué shapes."""
    r = max(0.5, size_in / 2.0)

    if kind == AppliqueShapeKind.CIRCLE:
        steps = 28
        return [
            (r * math.cos(2.0 * math.pi * i / steps), r * math.sin(2.0 * math.pi * i / steps))
            for i in range(steps)
        ]

    if kind == AppliqueShapeKind.STAR:
        pts: list[Point] = []
        inner_r = r * 0.42
        for i in range(10):
            angle = math.radians(-90.0 + i * 36.0)
            rad = r if i % 2 == 0 else inner_r
            pts.append((rad * math.cos(angle), rad * math.sin(angle)))
        return pts

    if kind == AppliqueShapeKind.DIAMOND:
        return [(0.0, -r), (r * 0.72, 0.0), (0.0, r), (-r * 0.72, 0.0)]

    if kind == AppliqueShapeKind.LEAF:
        # Pointed oval leaf along vertical axis
        pts = []
        steps = 12
        for i in range(steps):
            t = i / steps
            angle = -math.pi / 2.0 + math.pi * t
            pts.append((r * 0.55 * math.cos(angle), r * math.sin(angle)))
        for i in range(steps):
            t = i / steps
            angle = math.pi / 2.0 + math.pi * t
            pts.append((r * 0.55 * math.cos(angle), r * math.sin(angle)))
        return pts

    if kind == AppliqueShapeKind.HEART:
        pts = []
        steps = 32
        scale = r / 16.0
        for i in range(steps):
            t = 2.0 * math.pi * i / steps
            x = 16.0 * (math.sin(t) ** 3)
            y = -(
                13.0 * math.cos(t)
                - 5.0 * math.cos(2.0 * t)
                - 2.0 * math.cos(3.0 * t)
                - math.cos(4.0 * t)
            )
            pts.append((x * scale, y * scale))
        return pts

    raise ValueError(f"Unsupported applique shape kind: {kind!r}.")
