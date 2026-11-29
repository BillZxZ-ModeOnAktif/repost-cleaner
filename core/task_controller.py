"""Cooperative start / pause / resume / stop control.

All flags are ``threading.Event`` objects, so the GUI thread can flip them while
the worker coroutine runs on the asyncio thread. Workers call :meth:`checkpoint`
at safe points only - a click that has already been issued is always allowed to
finish and be verified before the worker looks at the stop flag again.
"""
from __future__ import annotations

import asyncio
import threading
from enum import Enum
from typing import Awaitable, Callable, Optional, TypeVar

from core.errors import StopRequested, TaskAlreadyRunning
from core.events import EventEmitter, EventKind
from core.models import BlockerKind

T = TypeVar("T")


class TaskState(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    BLOCKED = "blocked"      # waiting for the user to resolve a CAPTCHA / limit manually
    STOPPING = "stopping"
    STOPPED = "stopped"
    FINISHED = "finished"


class TaskController:
    poll_interval = 0.05

    def __init__(self, emitter: Optional[EventEmitter] = None):
        self._emitter = emitter
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._blocked = threading.Event()
        self._active = False
        self._final = TaskState.IDLE
        self._task_name = ""
        self._blocker: Optional[BlockerKind] = None
        self._last_notified: Optional[TaskState] = None

    # ----------------------------------------------------------------- state
    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def task_name(self) -> str:
        return self._task_name

    @property
    def blocker(self) -> Optional[BlockerKind]:
        return self._blocker

    @property
    def state(self) -> TaskState:
        with self._lock:
            if not self._active:
                return self._final
            if self._stop.is_set():
                return TaskState.STOPPING
            if self._blocked.is_set():
                return TaskState.BLOCKED
            if self._paused.is_set():
                return TaskState.PAUSED
            return TaskState.RUNNING

    def _notify(self) -> None:
        state = self.state
        if state != self._last_notified:
            self._last_notified = state
            if self._emitter:
                self._emitter.emit(EventKind.STATE, state=state.value, task=self._task_name)

    # --------------------------------------------------------- user commands
    def pause(self) -> None:
        with self._lock:
            if self._active and not self._stop.is_set():
                self._paused.set()
        self._notify()

    def resume(self) -> None:
        """Resume from Pause, or confirm that a blocker was handled manually."""
        with self._lock:
            self._paused.clear()
            was_blocked = self._blocked.is_set()
            self._blocked.clear()
        if was_blocked and self._emitter:
            self._emitter.emit(EventKind.UNBLOCKED)
        self._notify()

    def stop(self) -> None:
        with self._lock:
            if self._active:
                self._stop.set()
        self._notify()

    # ------------------------------------------------------ worker-side API
    def _raise_if_stopped(self) -> None:
        if self._stop.is_set():
            raise StopRequested()

    async def checkpoint(self) -> None:
        """Safe point: raise if stopped, wait while paused or blocked."""
        self._raise_if_stopped()
        while self._paused.is_set() or self._blocked.is_set():
            await asyncio.sleep(self.poll_interval)
            self._raise_if_stopped()

    async def sleep(self, seconds: float) -> None:
        """Interruptible delay: reacts to Stop within ``poll_interval``."""
        remaining = max(0.0, seconds)
        while remaining > 0:
            self._raise_if_stopped()
            step = min(self.poll_interval, remaining)
            await asyncio.sleep(step)
            remaining -= step
        self._raise_if_stopped()

    def enter_blocked(self, kind: BlockerKind) -> None:
        with self._lock:
            self._blocker = kind
            self._blocked.set()
        self._notify()

    async def wait_for_resume(self) -> None:
        while self._blocked.is_set():
            await asyncio.sleep(self.poll_interval)
            self._raise_if_stopped()
        self._raise_if_stopped()

    # ------------------------------------------------------------- lifecycle
    async def run(self, name: str, work: Callable[[], Awaitable[T]]) -> Optional[T]:
        with self._lock:
            if self._active:
                raise TaskAlreadyRunning(f"'{self._task_name}' is still running")
            self._active = True
            self._stop.clear()
            self._paused.clear()
            self._blocked.clear()
            self._blocker = None
            self._task_name = name
        self._notify()
        final = TaskState.STOPPED
        try:
            result = await work()
            final = TaskState.STOPPED if self._stop.is_set() else TaskState.FINISHED
            return result
        except StopRequested:
            final = TaskState.STOPPED
            return None
        finally:
            with self._lock:
                self._active = False
                self._final = final
                self._stop.clear()
                self._paused.clear()
                self._blocked.clear()
                self._blocker = None
            self._notify()
