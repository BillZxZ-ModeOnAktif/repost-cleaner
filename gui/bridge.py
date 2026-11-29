"""Qt <-> core bridge.

Core code publishes plain Python events from the worker thread. This QObject
re-emits them as Qt signals on the GUI thread (queued connection), so widgets
never have to think about threads.
"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from core.app_service import AppService
from core.events import Event, EventKind


class AppBridge(QObject):
    log = Signal(str, str, str, str, str)          # ts, level, action, video_id, message
    state_changed = Signal(str, str)                # state, task name
    scan_progress = Signal(int, int, str)           # seen, new, message
    removal_progress = Signal(int, int, int, int, int)  # done, total, removed, failed, uncertain
    data_changed = Signal()
    browser_status = Signal(dict)
    blocked = Signal(str, str)                      # kind, message
    unblocked = Signal()
    selector_failure = Signal(str)
    capability_report = Signal(bool, list)
    task_finished = Signal(str, object, object, str)  # task, result, error, state

    _raw = Signal(object)

    def __init__(self, service: AppService, parent: QObject | None = None):
        super().__init__(parent)
        self.service = service
        self._data_timer = QTimer(self)
        self._data_timer.setSingleShot(True)
        self._data_timer.setInterval(200)  # coalesce bursts of DB changes
        self._data_timer.timeout.connect(self.data_changed)
        self._raw.connect(self._dispatch, Qt.ConnectionType.QueuedConnection)
        self._unsubscribe = service.emitter.subscribe(self._raw.emit)

    def close(self) -> None:
        self._unsubscribe()
        self._data_timer.stop()

    def _dispatch(self, event: Event) -> None:
        d: dict[str, Any] = event.data
        k = event.kind
        if k == EventKind.LOG:
            self.log.emit(d["ts"], d["level"], d["action"], d.get("video_id", ""), d["message"])
        elif k == EventKind.STATE:
            self.state_changed.emit(d["state"], d.get("task", ""))
        elif k == EventKind.SCAN_PROGRESS:
            self.scan_progress.emit(d["seen"], d["new"], d.get("message", ""))
        elif k == EventKind.REMOVAL_PROGRESS:
            self.removal_progress.emit(d["done"], d["total"], d["removed"], d["failed"], d["uncertain"])
        elif k == EventKind.DATA_CHANGED:
            self._data_timer.start()
        elif k == EventKind.BROWSER_STATUS:
            self.browser_status.emit(dict(d))
        elif k == EventKind.BLOCKED:
            self.blocked.emit(d["kind"], d["message"])
        elif k == EventKind.UNBLOCKED:
            self.unblocked.emit()
        elif k == EventKind.SELECTOR_FAILURE:
            self.selector_failure.emit(d["message"])
        elif k == EventKind.CAPABILITY_REPORT:
            self.capability_report.emit(bool(d["ok"]), list(d["notes"]))
        elif k == EventKind.TASK_FINISHED:
            self.task_finished.emit(d["task"], d.get("result"), d.get("error"), d.get("state", ""))
