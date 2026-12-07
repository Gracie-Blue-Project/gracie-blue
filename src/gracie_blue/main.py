from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from gracie_blue.paths import asset_path
from gracie_blue.ui.main_window import MainWindow


def _resolve_app_icon() -> QIcon:
    # Check bundled/repo assets/ first, then standard XDG user icon location
    bundled_icon = asset_path("gracie-blue.svg")
    if bundled_icon.is_file():
        return QIcon(str(bundled_icon))
    xdg_icon = (
        Path.home()
        / ".local/share/icons/hicolor/scalable/apps/gracie-blue.svg"
    )
    if xdg_icon.is_file():
        return QIcon(str(xdg_icon))
    return QIcon.fromTheme("gracie-blue")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    app = QApplication(args)
    app.setApplicationName("Gracie Blue")
    app.setApplicationDisplayName("Gracie Blue")
    app.setDesktopFileName("gracie-blue")
    icon = _resolve_app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)

    window = MainWindow()
    launch_fpp = "--fpp" in args[1:]
    opened_from_cli = False
    for raw_arg in args[1:]:
        if raw_arg.startswith("-"):
            continue
        candidate = Path(raw_arg)
        if candidate.is_file():
            opened_from_cli = window.open_file(candidate)
            break

    window.show()
    if launch_fpp:
        QTimer.singleShot(0, window.open_fpp_designer)
    elif not opened_from_cli:
        recovered = window.check_and_offer_recovery()
        if not recovered:
            QTimer.singleShot(0, window.maybe_show_startup_welcome)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
