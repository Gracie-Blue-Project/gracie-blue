"""Tests for cross-platform paths, frozen resource loading, and release/privacy hygiene."""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

from gracie_blue import paths


def test_default_data_dir_respects_platform_and_xdg(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert paths.default_data_dir() == tmp_path / "xdg" / "gracie-blue"

    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    assert paths.default_data_dir() == Path.home() / ".local" / "share" / "gracie-blue"

    monkeypatch.setattr(sys, "platform", "darwin")
    assert (
        paths.default_data_dir()
        == Path.home() / "Library" / "Application Support" / "Gracie Blue"
    )

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LocalAppData"))
    assert paths.default_data_dir() == tmp_path / "LocalAppData" / "Gracie Blue"


def test_frozen_bundle_root_and_asset_resolution(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "gracie-blue.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "examples").mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)

    assert paths.bundle_root() == tmp_path
    assert paths.asset_path("gracie-blue.svg") == tmp_path / "assets" / "gracie-blue.svg"
    assert paths.examples_dir() == tmp_path / "examples"


def test_release_assets_icons_licenses_and_exif_scrubbing() -> None:
    repo = paths.bundle_root()
    for rel in (
        "LICENSE",
        "NOTICE",
        "THIRD_PARTY_LICENSES.md",
        "README.md",
        "packaging/gracie-blue.spec",
        "packaging/icons/gracie-blue.png",
        "packaging/icons/gracie-blue.ico",
        "packaging/icons/gracie-blue.icns",
        ".github/workflows/ci.yml",
        ".github/workflows/release.yml",
    ):
        target = repo / rel
        assert target.is_file() and target.stat().st_size > 0, f"Missing release file: {rel}"

    license_text = (repo / "LICENSE").read_text(encoding="utf-8")
    assert "GNU GENERAL PUBLIC LICENSE" in license_text
    assert "Version 3, 29 June 2007" in license_text

    portrait = paths.asset_path("gracie-blue-herself.jpg")
    assert portrait.is_file()
    with Image.open(portrait) as img:
        assert len(img.getexif()) == 0, "Portrait photo must not contain EXIF/GPS metadata"
        assert "exif" not in img.info
        assert "mp" not in img.info
