"""Background update check/download for the GUI (never blocks the UI thread)."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QObject, Signal

from config.settings import APP_VERSION
from core import updater


class UpdateController(QObject):
    available = Signal(object)        # UpdateInfo
    up_to_date = Signal()
    failed = Signal(str)
    progress = Signal(int, int)
    ready = Signal(object)            # Path of the verified installer

    def __init__(self, work_dir: Path, check: Optional[Callable] = None, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._dir = Path(work_dir) / "updates"
        self._check = check or updater.check_for_update
        self._cancel = threading.Event()

    def check(self) -> None:
        def run() -> None:
            try:
                info = self._check(APP_VERSION)
            except Exception as exc:
                self.failed.emit(str(exc))
                return
            self.available.emit(info) if info else self.up_to_date.emit()

        threading.Thread(target=run, daemon=True).start()

    def download(self, info: updater.UpdateInfo) -> None:
        self._cancel.clear()

        def run() -> None:
            try:
                path = updater.download_installer(info, self._dir, self.progress.emit, self._cancel.is_set)
            except Exception as exc:
                self.failed.emit(str(exc))
                return
            self.ready.emit(path)

        threading.Thread(target=run, daemon=True).start()

    def cancel(self) -> None:
        self._cancel.set()
