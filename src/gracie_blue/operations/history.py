from __future__ import annotations

import copy
from dataclasses import dataclass

from gracie_blue.models import QuiltDocument


@dataclass(frozen=True)
class HistoryEntry:
    """Single immutable snapshot entry in the document Undo/Redo timeline."""

    label: str
    document: QuiltDocument
    active_layer_id: str | None = None


class DocumentHistory:
    """Bounded Undo/Redo stack storing labeled QuiltDocument snapshots.

    Because QuiltDocument is lightweight vector geometry & metadata (with swatches
    referenced by path), snapshot history uses minimal memory and also enables
    direct click-to-jump navigation for Milestone 9's History Palette.
    """

    def __init__(self, *, max_steps: int = 100) -> None:
        if max_steps < 2:
            raise ValueError("max_steps must be >= 2.")
        self._max_steps = max_steps
        self._entries: list[HistoryEntry] = []
        self._index: int = -1

    @property
    def max_steps(self) -> int:
        return self._max_steps

    @property
    def entries(self) -> tuple[HistoryEntry, ...]:
        return tuple(self._entries)

    @property
    def current_index(self) -> int:
        return self._index

    @property
    def can_undo(self) -> bool:
        return self._index > 0

    @property
    def can_redo(self) -> bool:
        return 0 <= self._index < len(self._entries) - 1

    @property
    def undo_label(self) -> str | None:
        if not self.can_undo:
            return None
        return self._entries[self._index].label

    @property
    def redo_label(self) -> str | None:
        if not self.can_redo:
            return None
        return self._entries[self._index + 1].label

    def reset(
        self,
        document: QuiltDocument,
        *,
        active_layer_id: str | None = None,
        label: str = "Initial State",
    ) -> None:
        """Clear history and seed it with the initial document state."""
        self._entries = [
            HistoryEntry(
                label=label,
                document=copy.deepcopy(document),
                active_layer_id=active_layer_id,
            )
        ]
        self._index = 0

    def push(
        self,
        document: QuiltDocument,
        label: str,
        *,
        active_layer_id: str | None = None,
    ) -> None:
        """Record a new labeled state, discarding any redo branch beyond current_index."""
        if self._index < len(self._entries) - 1:
            self._entries = self._entries[: self._index + 1]

        self._entries.append(
            HistoryEntry(
                label=label.strip() or "Edit",
                document=copy.deepcopy(document),
                active_layer_id=active_layer_id,
            )
        )
        if len(self._entries) > self._max_steps:
            overflow = len(self._entries) - self._max_steps
            self._entries = self._entries[overflow:]
        self._index = len(self._entries) - 1

    def undo(self) -> HistoryEntry | None:
        """Step backward one entry and return a fresh deep copy of that state."""
        if not self.can_undo:
            return None
        self._index -= 1
        return self._clone_entry(self._entries[self._index])

    def redo(self) -> HistoryEntry | None:
        """Step forward one entry and return a fresh deep copy of that state."""
        if not self.can_redo:
            return None
        self._index += 1
        return self._clone_entry(self._entries[self._index])

    def jump_to(self, index: int) -> HistoryEntry | None:
        """Jump directly to a specific timeline index and return a fresh deep copy."""
        if not (0 <= index < len(self._entries)):
            return None
        self._index = index
        return self._clone_entry(self._entries[self._index])

    @staticmethod
    def _clone_entry(entry: HistoryEntry) -> HistoryEntry:
        return HistoryEntry(
            label=entry.label,
            document=copy.deepcopy(entry.document),
            active_layer_id=entry.active_layer_id,
        )
