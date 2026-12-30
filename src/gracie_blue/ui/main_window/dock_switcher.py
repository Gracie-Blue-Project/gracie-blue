"""Zero-scroll 2-row framed segmented pill switcher for Compact-mode dock rails."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtWidgets import QDockWidget, QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget


class CompactDockSwitcherBar(QFrame):
    """Framed 2-row segmented pill bar letting users jump directly to any docked panel."""

    def __init__(
        self,
        rows: Sequence[Sequence[tuple[str, QDockWidget]]],
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("CompactDockSwitcherBar")
        self.setProperty("compactPillTrack", True)
        self._docks: dict[str, QDockWidget] = {}
        self.buttons: dict[str, QPushButton] = {}
        self._syncing = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(3, 3, 3, 3)
        outer.setSpacing(3)

        for row in rows:
            row_lay = QHBoxLayout()
            row_lay.setContentsMargins(0, 0, 0, 0)
            row_lay.setSpacing(3)
            for label, dock in row:
                key = dock.objectName()
                self._docks[key] = dock
                btn = QPushButton(label.replace("&", "&&"), self)
                btn.setProperty("segPill", True)
                btn.setCheckable(True)
                btn.setMinimumWidth(0)
                btn.setToolTip(f"Show {dock.windowTitle()} panel")
                btn.clicked.connect(lambda _c=False, d=dock: self._activate_dock(d))
                row_lay.addWidget(btn, 1)
                self.buttons[key] = btn
                dock.visibilityChanged.connect(lambda _vis, k=key: self.sync_active_states())
            outer.addLayout(row_lay)

        self.sync_active_states()

    def _activate_dock(self, dock: QDockWidget) -> None:
        if self._syncing:
            return
        if dock.isHidden():
            dock.setVisible(True)
        dock.raise_()
        self.sync_active_states()

    def sync_active_states(self) -> None:
        """Highlight whichever docked panel is currently raised/visible in this stack."""
        if self._syncing:
            return
        self._syncing = True
        try:
            for key, btn in self.buttons.items():
                dock = self._docks[key]
                btn.setChecked(dock.isVisible() and not dock.isHidden())
        finally:
            self._syncing = False
