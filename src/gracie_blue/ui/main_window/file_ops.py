from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
)

from gracie_blue.models import (
    QuiltDocument,
)
from gracie_blue.storage import (
    load_project,
    save_project,
)
from gracie_blue.ui.dialogs import (
    NewQuiltDialog,
)
from gracie_blue.ui.main_window.constants import (
    GRACIE_FILE_FILTER,
)


class MainWindowFileOpsMixin:
    """MainWindowFileOpsMixin for MainWindow."""

    def _refresh_recent_files_menu(self) -> None:
        self.recent_files_menu.clear()
        recent = self._recent_files.list_existing()
        if not recent:
            empty = QAction("(No Recent Files)", self)
            empty.setEnabled(False)
            self.recent_files_menu.addAction(empty)
            return
        for idx, path in enumerate(recent):
            act = QAction(f"&{idx + 1}. {path.name}", self)
            act.setToolTip(str(path))
            act.triggered.connect(lambda _c=False, p=path: self._open_recent_file(p))
            self.recent_files_menu.addAction(act)
        self.recent_files_menu.addSeparator()
        clear_act = QAction("Clear Recent Files", self)
        clear_act.triggered.connect(self._clear_recent_files)
        self.recent_files_menu.addAction(clear_act)

    def _open_recent_file(self, path: Path) -> None:
        if not self._confirm_discard_changes():
            return
        self.open_file(path)

    def _clear_recent_files(self) -> None:
        self._recent_files.clear()
        self._refresh_recent_files_menu()

    def _on_autosave_tick(self) -> None:
        if self._is_modified:
            self.autosave_now()

    def autosave_now(self) -> Path:
        return self._autosave.write_recovery(
            self._document, source_path=self._current_file
        )

    def has_autosave_recovery(self) -> bool:
        return self._autosave.has_recovery()

    def recover_autosave(self) -> bool:
        try:
            recovered = self._autosave.load_recovery()
        except (ValueError, OSError) as exc:
            QMessageBox.warning(
                self,
                "Autosave Recovery Failed",
                f"The autosaved recovery snapshot could not be loaded and will be ignored:\n{exc}",
            )
            self._autosave.clear_recovery()
            return False
        if recovered is None:
            return False
        doc, src_path = recovered
        self.load_document(doc, file_path=src_path)
        self._is_modified = True
        self._update_window_title()
        self.update_live_stash_meter()
        self._refresh_place_block_coloring_bar()
        self.statusBar().showMessage("Recovered unsaved quilt from autosave", 4000)
        return True

    def check_and_offer_recovery(self) -> bool:
        """Offer crash recovery interactively on desktop startup if a snapshot exists."""
        if not self.has_autosave_recovery():
            return False
        meta = self._autosave.recovery_metadata() or {}
        qname = meta.get("quilt_name") or "Untitled Quilt"
        choice = QMessageBox.question(
            self,
            "Recover Unsaved Quilt?",
            f"An autosaved recovery snapshot for '{qname}' was found.\n"
            "Would you like to restore it?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if choice == QMessageBox.StandardButton.Yes:
            return self.recover_autosave()
        self._autosave.clear_recovery()
        return False

    # ------------------------------------------------------------------
    # File operations (New / Open / Save / Save As)
    # ------------------------------------------------------------------

    def load_document(self, document: QuiltDocument, *, file_path: Path | None = None) -> None:
        self._document = document
        self._current_file = file_path
        self._is_modified = False
        self._refresh_palette()
        self.canvas.set_document(self._document, fit_view=True)
        self.set_display_units(self._document.display_units, record_history=False)
        self._refresh_layers_panel()
        self.history.reset(
            self._document,
            active_layer_id=self.canvas.active_layer_id,
            label="Opened" if file_path else "New Quilt",
        )
        self._sync_history_actions()
        if file_path is not None:
            self._recent_files.add(file_path)
            self._refresh_recent_files_menu()
        self._update_window_title()
        self.update_live_stash_meter()
        self._refresh_place_block_coloring_bar()

    def open_file(self, path: Path | str) -> bool:
        target = Path(path)
        try:
            doc = load_project(target)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Failed to Open Quilt",
                f"Could not open '{target}':\n{exc}",
            )
            return False
        self.load_document(doc, file_path=target)
        self.statusBar().showMessage(f"Opened {target.name}", 3000)
        return True

    def save_file(self, path: Path | str | None = None) -> bool:
        target = Path(path) if path is not None else self._current_file
        if target is None:
            return self._on_file_save_as()
        if target.suffix.lower() != ".gracie":
            target = target.with_suffix(".gracie")
        try:
            save_project(self._document, target)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Failed to Save Quilt",
                f"Could not save '{target}':\n{exc}",
            )
            return False
        self._current_file = target
        self._is_modified = False
        self._recent_files.add(target)
        self._refresh_recent_files_menu()
        self._autosave.clear_recovery()
        self._update_window_title()
        self.update_live_stash_meter()
        self._refresh_place_block_coloring_bar()
        self.statusBar().showMessage(f"Saved {target.name}", 3000)
        return True

    def _confirm_discard_changes(self) -> bool:
        if not self._is_modified:
            return True
        choice = QMessageBox.question(
            self,
            "Unsaved Changes",
            f"Save changes to '{self._document.name}' before continuing?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if choice == QMessageBox.StandardButton.Save:
            return self.save_file()
        if choice == QMessageBox.StandardButton.Discard:
            return True
        return False

    def _on_file_new(
        self,
        _checked: bool = False,
        *,
        initial_grid_type: str = "modular",
    ) -> None:
        if not self._confirm_discard_changes():
            return
        dialog = NewQuiltDialog(self, initial_grid_type=initial_grid_type)
        if dialog.exec() == NewQuiltDialog.DialogCode.Accepted:
            self.load_document(dialog.build_document(), file_path=None)

    def _on_file_open(self) -> None:
        if not self._confirm_discard_changes():
            return
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Open Quilt Project",
            str(self._current_file.parent) if self._current_file else "",
            GRACIE_FILE_FILTER,
        )
        if selected:
            self.open_file(selected)

    def _on_file_save(self) -> bool:
        return self.save_file()

    def _on_file_save_as(self) -> bool:
        default_dir = (
            str(self._current_file)
            if self._current_file
            else f"{self._document.name}.gracie"
        )
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Save Quilt Project",
            default_dir,
            GRACIE_FILE_FILTER,
        )
        if not selected:
            return False
        return self.save_file(selected)

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._confirm_discard_changes():
            event.ignore()
            return
        self.save_studio_settings()
        self._autosave_timer.stop()
        if hasattr(self, "_stash_meter_timer"):
            self._stash_meter_timer.stop()
        self._autosave.clear_recovery()
        if getattr(self, "_app_filter_installed", False):
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
            if app is not None:
                app.removeEventFilter(self)
            self._app_filter_installed = False
        if self._temp_session_dir is not None and self._temp_session_dir.exists():
            import shutil

            shutil.rmtree(self._temp_session_dir, ignore_errors=True)
        if self._owns_repo:
            self._library_repo.close()
        event.accept()
