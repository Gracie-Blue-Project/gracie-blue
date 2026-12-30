from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from gracie_blue.models import QuiltDocument
from gracie_blue.paths import default_data_dir
from gracie_blue.storage.project_io import load_project, save_project


def _atomic_write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent),
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


class RecentFilesStore:
    """Persists a MRU list of recently opened/saved .gracie project paths."""

    def __init__(
        self,
        config_path: Path | str | None = None,
        *,
        max_items: int = 10,
    ) -> None:
        self._path = (
            Path(config_path)
            if config_path is not None
            else (default_data_dir() / "recent_files.json")
        )
        self._max_items = max(1, max_items)

    @property
    def path(self) -> Path:
        return self._path

    def list_all(self) -> list[Path]:
        if not self._path.is_file():
            return []
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(raw, list):
            return []
        return [Path(str(item)) for item in raw if isinstance(item, str) and item.strip()]

    def list_existing(self) -> list[Path]:
        return [p for p in self.list_all() if p.is_file()]

    def add(self, project_path: Path | str) -> list[Path]:
        resolved = Path(project_path).resolve()
        current = [p for p in self.list_all() if p != resolved]
        updated = [resolved, *current][: self._max_items]
        _atomic_write_json(self._path, [str(p) for p in updated])
        return updated

    def clear(self) -> None:
        _atomic_write_json(self._path, [])


class AutosaveManager:
    """Manages periodic crash-recovery snapshots separate from user saves."""

    def __init__(self, autosave_dir: Path | str | None = None) -> None:
        self._dir = (
            Path(autosave_dir)
            if autosave_dir is not None
            else (default_data_dir() / "autosave")
        )
        self._project_path = self._dir / "recovery.gracie"
        self._meta_path = self._dir / "recovery.meta.json"

    @property
    def recovery_file(self) -> Path:
        return self._project_path

    def has_recovery(self) -> bool:
        return self._project_path.is_file()

    def write_recovery(
        self,
        document: QuiltDocument,
        *,
        source_path: Path | str | None = None,
    ) -> Path:
        """Atomically save a crash-recovery copy of the current document."""
        save_project(document, self._project_path)
        meta = {
            "quilt_name": document.name,
            "source_path": str(Path(source_path).resolve()) if source_path else None,
            "saved_at": datetime.now(UTC).isoformat(),
        }
        _atomic_write_json(self._meta_path, meta)
        return self._project_path

    def recovery_metadata(self) -> dict[str, str | None] | None:
        if not self.has_recovery():
            return None
        if not self._meta_path.is_file():
            return {"quilt_name": None, "source_path": None, "saved_at": None}
        try:
            data = json.loads(self._meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            return {"quilt_name": None, "source_path": None, "saved_at": None}
        if not isinstance(data, dict):
            return {"quilt_name": None, "source_path": None, "saved_at": None}
        return {
            "quilt_name": str(data["quilt_name"]) if data.get("quilt_name") is not None else None,
            "source_path": (
                str(data["source_path"]) if data.get("source_path") is not None else None
            ),
            "saved_at": str(data["saved_at"]) if data.get("saved_at") is not None else None,
        }

    def load_recovery(self) -> tuple[QuiltDocument, Path | None] | None:
        """Load the recovery document and its original file path (if any)."""
        if not self.has_recovery():
            return None
        doc = load_project(self._project_path)
        meta = self.recovery_metadata() or {}
        raw_src = meta.get("source_path")
        return (doc, Path(raw_src) if raw_src else None)

    def clear_recovery(self) -> None:
        """Remove crash-recovery files (called after clean save or clean exit)."""
        for p in (self._project_path, self._meta_path):
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
