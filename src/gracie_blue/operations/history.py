from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime

from gracie_blue.models import QuiltDocument


def _now_timestamp() -> str:
    return datetime.now().strftime("%H:%M:%S")


@dataclass(frozen=True)
class HistoryEntry:
    """Single immutable snapshot entry in the document Undo/Redo timeline."""

    label: str
    document: QuiltDocument
    active_layer_id: str | None = None
    created_at: str = field(default_factory=_now_timestamp)


@dataclass(frozen=True)
class HistorySnapshot:
    """Named pinned milestone that survives timeline branching and step-limit pruning."""

    id: str
    name: str
    document: QuiltDocument
    active_layer_id: str | None = None
    created_at: str = field(default_factory=_now_timestamp)


class DocumentHistory:
    """Bounded Undo/Redo stack storing labeled QuiltDocument entries and pinned snapshots.

    Because QuiltDocument is lightweight vector geometry & metadata (with swatches
    referenced by path), snapshot history uses minimal memory and enables both
    direct click-to-jump navigation and named pinned milestones.
    """

    def __init__(self, *, max_steps: int = 100) -> None:
        if max_steps < 2:
            raise ValueError("max_steps must be >= 2.")
        self._max_steps = max_steps
        self._entries: list[HistoryEntry] = []
        self._index: int = -1
        self._snapshots: list[HistorySnapshot] = []
        self._snapshot_seq: int = 0

    @property
    def max_steps(self) -> int:
        return self._max_steps

    @property
    def entries(self) -> tuple[HistoryEntry, ...]:
        return tuple(self._entries)

    @property
    def snapshots(self) -> tuple[HistorySnapshot, ...]:
        return tuple(self._snapshots)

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
        """Clear history & pinned snapshots and seed with the initial document state."""
        self._entries = [
            HistoryEntry(
                label=label,
                document=copy.deepcopy(document),
                active_layer_id=active_layer_id,
            )
        ]
        self._index = 0
        self._snapshots = []
        self._snapshot_seq = 0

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

    def save_snapshot(
        self,
        name: str | None = None,
        *,
        entry_index: int | None = None,
    ) -> HistorySnapshot | None:
        """Pin a named immutable snapshot from entry_index (defaults to current_index)."""
        idx = self._index if entry_index is None else int(entry_index)
        if not (0 <= idx < len(self._entries)):
            return None
        self._snapshot_seq += 1
        snap_id = f"snap_{self._snapshot_seq}"
        snap_name = (name or "").strip() or f"Snapshot {self._snapshot_seq}"
        entry = self._entries[idx]
        snap = HistorySnapshot(
            id=snap_id,
            name=snap_name,
            document=copy.deepcopy(entry.document),
            active_layer_id=entry.active_layer_id,
        )
        self._snapshots.append(snap)
        return self._clone_snapshot(snap)

    def restore_snapshot(self, snapshot_id: str) -> HistoryEntry | None:
        """Restore a pinned snapshot as a new undoable timeline state."""
        snap = next((s for s in self._snapshots if s.id == snapshot_id), None)
        if snap is None:
            return None
        self.push(
            snap.document,
            f"Restore Snapshot: {snap.name}",
            active_layer_id=snap.active_layer_id,
        )
        return self._clone_entry(self._entries[self._index])

    def rename_snapshot(self, snapshot_id: str, new_name: str) -> bool:
        """Rename a pinned snapshot without altering its saved document state."""
        cleaned = new_name.strip()
        if not cleaned:
            return False
        for i, snap in enumerate(self._snapshots):
            if snap.id == snapshot_id:
                self._snapshots[i] = HistorySnapshot(
                    id=snap.id,
                    name=cleaned,
                    document=snap.document,
                    active_layer_id=snap.active_layer_id,
                    created_at=snap.created_at,
                )
                return True
        return False

    def delete_snapshot(self, snapshot_id: str) -> bool:
        """Remove a pinned snapshot by id."""
        before = len(self._snapshots)
        self._snapshots = [s for s in self._snapshots if s.id != snapshot_id]
        return len(self._snapshots) < before

    def rename_entry(self, index: int, new_label: str) -> bool:
        """Update the label of an existing timeline step."""
        cleaned = new_label.strip()
        if not cleaned or not (0 <= index < len(self._entries)):
            return False
        cur = self._entries[index]
        self._entries[index] = HistoryEntry(
            label=cleaned,
            document=cur.document,
            active_layer_id=cur.active_layer_id,
            created_at=cur.created_at,
        )
        return True

    def trim_after(self, index: int) -> int:
        """Discard all timeline entries strictly after index; return trimmed count."""
        if not (0 <= index < len(self._entries)):
            return 0
        trimmed = len(self._entries) - (index + 1)
        if trimmed <= 0:
            return 0
        self._entries = self._entries[: index + 1]
        self._index = min(self._index, index)
        return trimmed

    def clear_history(self, *, keep_label: str | None = None) -> bool:
        """Collapse the timeline to just the current state while preserving pinned snapshots."""
        if not self._entries:
            return False
        cleaned = (keep_label or "").strip()
        if len(self._entries) <= 1 and not cleaned:
            return False
        cur = self._entries[self._index]
        self._entries = [
            HistoryEntry(
                label=cleaned or cur.label,
                document=copy.deepcopy(cur.document),
                active_layer_id=cur.active_layer_id,
                created_at=cur.created_at,
            )
        ]
        self._index = 0
        return True

    @staticmethod
    def _clone_entry(entry: HistoryEntry) -> HistoryEntry:
        return HistoryEntry(
            label=entry.label,
            document=copy.deepcopy(entry.document),
            active_layer_id=entry.active_layer_id,
            created_at=entry.created_at,
        )

    @staticmethod
    def _clone_snapshot(snap: HistorySnapshot) -> HistorySnapshot:
        return HistorySnapshot(
            id=snap.id,
            name=snap.name,
            document=copy.deepcopy(snap.document),
            active_layer_id=snap.active_layer_id,
            created_at=snap.created_at,
        )
