"""Tiny thread-safe publish/subscribe used to decouple core logic from the GUI."""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List

_log = logging.getLogger("repostcleaner.events")


class EventKind(str, Enum):
    LOG = "log"
    STATE = "state"
    SCAN_PROGRESS = "scan_progress"
    REMOVAL_PROGRESS = "removal_progress"
    DATA_CHANGED = "data_changed"
    BROWSER_STATUS = "browser_status"
    BLOCKED = "blocked"
    UNBLOCKED = "unblocked"
    SELECTOR_FAILURE = "selector_failure"
    CAPABILITY_REPORT = "capability_report"
    TASK_FINISHED = "task_finished"


@dataclass(frozen=True)
class Event:
    kind: EventKind
    data: Dict[str, Any] = field(default_factory=dict)


Callback = Callable[[Event], None]


class EventEmitter:
    def __init__(self) -> None:
        self._subs: List[Callback] = []
        self._lock = threading.Lock()

    def subscribe(self, callback: Callback) -> Callable[[], None]:
        with self._lock:
            self._subs.append(callback)

        def unsubscribe() -> None:
            with self._lock:
                if callback in self._subs:
                    self._subs.remove(callback)

        return unsubscribe

    def emit(self, kind: EventKind, /, **data: Any) -> None:
        event = Event(kind, data)
        with self._lock:
            subs = list(self._subs)
        for cb in subs:
            try:
                cb(event)
            except Exception:  # a broken listener must never break the worker
                _log.exception("event listener failed for %s", kind)
