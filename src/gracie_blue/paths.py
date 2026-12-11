"""Cross-platform asset and user-data path resolution (source & frozen builds)."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def bundle_root() -> Path:
    """Return the root directory containing bundled assets and example quilts.

    When running from a PyInstaller bundle, returns ``sys._MEIPASS``.
    When running from source / editable install, returns the repository root.
    """
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        return Path(meipass)
    return Path(__file__).resolve().parents[2]


def asset_path(*parts: str) -> Path:
    """Locate a file inside the bundled ``assets/`` directory."""
    primary = bundle_root() / "assets" / Path(*parts)
    if primary.exists():
        return primary
    return Path(__file__).resolve().parent / "assets" / Path(*parts)


def ui_asset_path(filename: str) -> Path:
    """Locate a UI asset (such as SVG chevrons or checkmarks) in ``gracie_blue/ui/resources/``."""
    direct = Path(__file__).resolve().parent / "ui" / "resources" / filename
    if direct.exists():
        return direct
    return bundle_root() / "gracie_blue" / "ui" / "resources" / filename


def examples_dir() -> Path | None:
    """Return the bundled ``examples/`` directory if present."""
    candidate = bundle_root() / "examples"
    if candidate.is_dir():
        return candidate
    return None


def default_data_dir() -> Path:
    """Return the per-user writable data directory for Gracie Blue.

    - Respects ``XDG_DATA_HOME`` when explicitly set (Linux & test overrides).
    - Windows: ``%LOCALAPPDATA%\\Gracie Blue``
    - macOS: ``~/Library/Application Support/Gracie Blue``
    - Linux / POSIX: ``~/.local/share/gracie-blue``
    """
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "gracie-blue"
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
        return base / "Gracie Blue"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Gracie Blue"
    return Path.home() / ".local" / "share" / "gracie-blue"
