"""Shared pytest configuration, Qt application fixture, and per-test hang watchdog."""

from __future__ import annotations

import faulthandler
import os
import sys

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog

_DEFAULT_TEST_TIMEOUT_SEC = 30.0


def _resolve_test_timeout_sec() -> float:
    raw = os.environ.get("GRACIE_TEST_TIMEOUT_SEC", "").strip()
    if not raw:
        return _DEFAULT_TEST_TIMEOUT_SEC
    try:
        return max(0.0, float(raw))
    except ValueError:
        return _DEFAULT_TEST_TIMEOUT_SEC


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    """Return the shared QApplication instance for offscreen UI tests."""
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication([])


@pytest.fixture(autouse=True)
def _per_test_timeout_watchdog(request: pytest.FixtureRequest):
    """Fail hung tests with a stack dump and unwind stuck offscreen Qt modal dialogs.

    Configure with ``GRACIE_TEST_TIMEOUT_SEC`` (default ``30``; ``0`` disables).
    """
    timeout_sec = _resolve_test_timeout_sec()
    if timeout_sec <= 0.0:
        yield
        return

    timed_out_reason: list[str] = []
    app = QApplication.instance()
    timer: QTimer | None = None

    if isinstance(app, QApplication):
        modal_timeout_ms = int(max(1.0, timeout_sec - 2.0) * 1000.0)
        timer = QTimer()
        timer.setSingleShot(True)

        def _unwind_stuck_modal() -> None:
            active_app = QApplication.instance()
            if not isinstance(active_app, QApplication):
                return
            blocker = active_app.activeModalWidget() or active_app.activePopupWidget()
            if blocker is None:
                return
            title = blocker.windowTitle() if hasattr(blocker, "windowTitle") else ""
            label = f"{type(blocker).__name__}({title!r})" if title else type(blocker).__name__
            msg = (
                f"Test '{request.node.nodeid}' hung after {modal_timeout_ms / 1000.0:.1f}s "
                f"inside active Qt modal/popup: {label}"
            )
            timed_out_reason.append(msg)
            sys.stderr.write(f"\n[watchdog] {msg}\n")
            faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
            if isinstance(blocker, QDialog):
                blocker.reject()
            else:
                blocker.close()

        timer.timeout.connect(_unwind_stuck_modal)
        timer.start(modal_timeout_ms)

    faulthandler.dump_traceback_later(timeout_sec, repeat=False, exit=True, file=sys.stderr)
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    if timed_out_reason:
        pytest.fail(timed_out_reason[0], pytrace=False)
