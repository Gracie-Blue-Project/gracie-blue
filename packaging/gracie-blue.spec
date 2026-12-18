# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller (--onedir) build specification for Gracie Blue.

Builds dynamically linked packages (preserving PySide6 LGPLv3 shared libraries):
  - Windows: dist/GracieBlue/GracieBlue.exe
  - macOS:   dist/Gracie Blue.app
  - Linux:   dist/GracieBlue/GracieBlue
"""

from __future__ import annotations

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs

SPEC_DIR = Path(SPECPATH).resolve()
REPO_ROOT = SPEC_DIR.parent
SRC_DIR = REPO_ROOT / "src"
ICON_DIR = SPEC_DIR / "icons"

APP_VERSION = "0.1.0"

if sys.platform == "win32":
    ICON_FILE = str(ICON_DIR / "gracie-blue.ico")
elif sys.platform == "darwin":
    ICON_FILE = str(ICON_DIR / "gracie-blue.icns")
else:
    ICON_FILE = str(ICON_DIR / "gracie-blue.png")

datas: list[tuple[str, str]] = [
    (str(REPO_ROOT / "assets" / "gracie-blue.svg"), "assets"),
    (str(REPO_ROOT / "assets" / "gracie-blue-herself.jpg"), "assets"),
    (str(REPO_ROOT / "LICENSE"), "."),
    (str(REPO_ROOT / "NOTICE"), "."),
    (str(REPO_ROOT / "THIRD_PARTY_LICENSES.md"), "."),
]

for svg_file in sorted((SRC_DIR / "gracie_blue" / "ui" / "resources").glob("*.svg")):
    datas.append((str(svg_file), "gracie_blue/ui/resources"))

for example_file in sorted((REPO_ROOT / "examples").glob("*.gracie")):
    datas.append((str(example_file), "examples"))

excludes = [
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DExtras",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DRender",
    "PySide6.QtBluetooth",
    "PySide6.QtCharts",
    "PySide6.QtConcurrent",
    "PySide6.QtDataVisualization",
    "PySide6.QtDBus",
    "PySide6.QtDesigner",
    "PySide6.QtGraphs",
    "PySide6.QtGraphsWidgets",
    "PySide6.QtHelp",
    "PySide6.QtHttpServer",
    "PySide6.QtLocation",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtNetwork",
    "PySide6.QtNetworkAuth",
    "PySide6.QtNfc",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtPositioning",
    "PySide6.QtPrintSupport",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickControls2",
    "PySide6.QtQuickWidgets",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtSensors",
    "PySide6.QtSerialBus",
    "PySide6.QtSerialPort",
    "PySide6.QtSpatialAudio",
    "PySide6.QtSql",
    "PySide6.QtStateMachine",
    "PySide6.QtSvgWidgets",
    "PySide6.QtTest",
    "PySide6.QtTextToSpeech",
    "PySide6.QtUiTools",
    "PySide6.QtWebChannel",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebSockets",
    "PySide6.QtXml",
    "tkinter",
    "unittest",
]

a = Analysis(
    [str(SRC_DIR / "gracie_blue" / "main.py")],
    pathex=[str(SRC_DIR)],
    binaries=collect_dynamic_libs("shapely"),
    datas=datas,
    hiddenimports=[
        "PySide6.QtSvg",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GracieBlue",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON_FILE,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="GracieBlue",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Gracie Blue.app",
        icon=ICON_FILE,
        bundle_identifier="org.gracieblue.studio",
        info_plist={
            "CFBundleDisplayName": "Gracie Blue",
            "CFBundleShortVersionString": APP_VERSION,
            "CFBundleVersion": APP_VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
            "CFBundleDocumentTypes": [
                {
                    "CFBundleTypeName": "Gracie Blue Quilt Project",
                    "CFBundleTypeExtensions": ["gracie"],
                    "CFBundleTypeRole": "Editor",
                }
            ],
        },
    )
