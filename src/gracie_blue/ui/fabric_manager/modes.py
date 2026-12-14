from __future__ import annotations

from enum import Enum


class FabricManagerMode(Enum):
    GALLERY = "gallery"
    COLOR_MAP = "color_map"
    COMPARE = "compare"
    STASH = "stash"
    CLEANUP = "cleanup"


FABRIC_MODE_TITLES: dict[FabricManagerMode, str] = {
    FabricManagerMode.GALLERY: "Gallery",
    FabricManagerMode.COLOR_MAP: "Color & Value Map",
    FabricManagerMode.COMPARE: "Compare & Audition",
    FabricManagerMode.STASH: "Stash View",
    FabricManagerMode.CLEANUP: "Cleanup & Tags",
}

FABRIC_MODE_HINTS: dict[FabricManagerMode, str] = {
    FabricManagerMode.GALLERY: (
        "Gallery (1): Click to inspect · Ctrl/Shift+Click multi-select · "
        "Double-click to Use on Quilt · Del to delete"
    ),
    FabricManagerMode.COLOR_MAP: (
        "Color & Value Map (2): Spot value gaps & hue clusters · "
        "Ctrl+Click multi-select · Toggle Grayscale to check contrast"
    ),
    FabricManagerMode.COMPARE: (
        "Compare & Audition (3): Side-by-side scale-accurate swatches, "
        "2×2 block audition & CIELAB ΔE contrast check"
    ),
    FabricManagerMode.STASH: (
        "Stash View (4): Owned yardage & pre-cuts · "
        "Type shorthand (e.g. '3 fq Kona Indigo Bin B') or click +FQ / +1 yd"
    ),
    FabricManagerMode.CLEANUP: (
        "Cleanup & Tags (5): Find & merge duplicate fabrics, "
        "rename or prune tags, and restore starter fabrics"
    ),
}
