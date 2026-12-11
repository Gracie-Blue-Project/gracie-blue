"""Shared pytest configuration and Qt application fixture."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    """Return the shared QApplication instance for offscreen UI tests."""
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication([])
