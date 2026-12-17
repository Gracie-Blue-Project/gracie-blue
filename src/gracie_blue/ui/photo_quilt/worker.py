"""Background QThread worker for non-blocking Photo-to-Quilt & Photo-to-FPP generation."""

from __future__ import annotations

import threading
from typing import Any, Literal

from PySide6.QtCore import QObject, QThread, Signal

from gracie_blue.models import Fabric
from gracie_blue.operations.photo_quilt import (
    GenerationCancelledError,
    generate_photo_fpp_pattern,
    generate_photo_mosaic_quilt,
)


class PhotoGenerationWorker(QThread):
    """Cancelable background worker running Mosaic or FPP generation off the UI thread."""

    progress = Signal(int, int, str)  # job_id, pct, message
    finished_mosaic = Signal(int, object)  # job_id, PhotoMosaicResult
    finished_fpp = Signal(int, object)  # job_id, PhotoFPPResult
    cancelled = Signal(int)  # job_id
    failed = Signal(int, str)  # job_id, error_message

    def __init__(
        self,
        *,
        job_id: int,
        mode: Literal["mosaic", "fpp"],
        source: str,
        fabric_pool: list[Fabric],
        params: dict[str, Any],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.job_id = int(job_id)
        self._mode = mode
        self._source = source
        self._fabric_pool = list(fabric_pool)
        self._params = dict(params)
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def run(self) -> None:
        def _on_progress(pct: int, msg: str) -> None:
            if not self._cancel_event.is_set():
                self.progress.emit(self.job_id, int(pct), str(msg))

        try:
            if self._mode == "mosaic":
                res = generate_photo_mosaic_quilt(
                    self._source,
                    self._fabric_pool,
                    progress_callback=_on_progress,
                    cancel_check=self._cancel_event.is_set,
                    **self._params,
                )
                if self._cancel_event.is_set():
                    self.cancelled.emit(self.job_id)
                else:
                    self.finished_mosaic.emit(self.job_id, res)
            else:
                res_fpp = generate_photo_fpp_pattern(
                    self._source,
                    self._fabric_pool,
                    progress_callback=_on_progress,
                    cancel_check=self._cancel_event.is_set,
                    **self._params,
                )
                if self._cancel_event.is_set():
                    self.cancelled.emit(self.job_id)
                else:
                    self.finished_fpp.emit(self.job_id, res_fpp)
        except GenerationCancelledError:
            self.cancelled.emit(self.job_id)
        except Exception as exc:
            if self._cancel_event.is_set():
                self.cancelled.emit(self.job_id)
            else:
                self.failed.emit(self.job_id, str(exc))
