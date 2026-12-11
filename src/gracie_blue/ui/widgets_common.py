"""Shared lightweight Qt widget helpers."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame


def make_vsep(border_hex: str) -> QFrame:
    """Create a 1x20 vertical separator line styled with ``border_hex``."""
    sep = QFrame()
    sep.setFixedWidth(1)
    sep.setFixedHeight(20)
    sep.setStyleSheet(f"background-color: {border_hex}; border: none;")
    return sep
