"""Facade used by the GUI. Qt-free, so it is fully testable and reusable.

Every method is safe to call from the GUI thread; the real work happens on the
async runner thread. Results flow back through the :class:`EventEmitter`.
"""
from __future__ import annotations

import concurrent.futures
import threading
from typing import Any, Awaitable, Callable, Dict, List, Optional, Protocol, Sequence

from config.selectors import load_selectors, write_override_template
from config.settings import AppPaths, Settings
from core.async_runner import AsyncRunner
from core.browser_manager import BrowserManager
from core.driver import PageDriver
from core.errors import (
    BrowserLaunchError,
    BrowserNotReady,
    ConfirmationRequired,
    NotLoggedIn,
    ProfileMismatch,
    RepostCleanerError,
    SelectorError,
    StopRequested,
    TaskAlreadyRunning,
)
from core.events import EventEmitter, EventKind
from core.models import RepostStatus
from core.playwright_driver import PlaywrightDriver
from core.repost_manager import RepostRemover, run_capability_check
from core.task_controller import TaskController, TaskState
from core.tiktok_scanner import TikTokScanner
from database.database import Database
from utils.helpers import is_tiktok_post_url
from utils.logger import ActivityLog

_SETTINGS_KEY = "settings"


class BrowserLike(Protocol):
    @property
    def is_running(self) -> bool: ...
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def logout_local(self) -> None: ...
    async def clear_local_session(self) -> None: ...


class AppService:
    def __init__(
        self,
        paths: AppPaths,
        *,
        browser: Optional[BrowserLike] = None,
        driver: Optional[PageDriver] = None,
        url_validator: Optional[Callable[[str], bool]] = None,
        runner: Optional[AsyncRunner] = None,
    ):
        self.paths = paths
        self.emitter = EventEmitter()
        self.db = Database(paths.db_path)
        self._settings_lock = threading.Lock()
        self._settings = Settings.from_json(self.db.get_setting(_SETTINGS_KEY))
        self.log = ActivityLog(self.db, self.emitter)
        self.controller = TaskController(self.emitter)
        self.runner = runner or AsyncRunner()
        self.url_validator = url_validator or is_tiktok_post_url

        self.selectors, self.blockers, warnings = load_selectors(paths.selectors_override)
        if browser is None:
            browser = BrowserManager(paths.browser_profile, lambda: self.settings, self.emitter)
        self.browser: BrowserLike = browser
        if driver is None:
            driver = PlaywrightDriver(browser, lambda: self.settings, self.selectors, self.blockers)  # type: ignore[arg-type]
        self.driver: PageDriver = driver

        self.scanner = TikTokScanner(self.driver, self.db, lambda: self.settings, self.controller, self.log, self.emitter, self.url_validator)
        self.remover = RepostRemover(self.driver, self.db, lambda: self.settings, self.controller, self.log, self.emitter, self.url_validator)

        self.db.set_on_change(lambda: self.emitter.emit(EventKind.DATA_CHANGED))
        self.runner.start()
        for w in warnings:
            self.log.warning("config", w)

    # -------------------------------------------------------------- settings
    @property
    def settings(self) -> Settings:
        with self._settings_lock:
            return self._settings

    def update_settings(self, new: Settings) -> Settings:
        new = Settings.from_json(new.to_json()).normalize()
        with self._settings_lock:
            self._settings = new
        self.db.set_setting(_SETTINGS_KEY, new.to_json())
        self.log.info("settings", "Settings saved.")
        return new

    def create_selector_template(self) -> str:
        return str(write_override_template(self.paths.selectors_override))

    # ----------------------------------------------------------------- query
    def counts(self) -> Dict[str, int]:
        return self.db.counts()

    @property
    def state(self) -> TaskState:
        return self.controller.state

    # ------------------------------------------------------ async plumbing
    def _submit(self, coro: Awaitable[Any]) -> "concurrent.futures.Future[Any]":
        return self.runner.submit(coro)  # type: ignore[arg-type]

    def _friendly(self, exc: BaseException) -> str:
        if isinstance(exc, (BrowserNotReady, BrowserLaunchError, NotLoggedIn, ProfileMismatch, SelectorError, ConfirmationRequired, TaskAlreadyRunning)):
            return str(exc)
        return f"Unexpected error: {type(exc).__name__}: {exc}"

    async def _task(self, name: str, work: Callable[[], Awaitable[Any]]) -> Any:
        """Run ``work`` as the single active task; never lets an exception escape."""
        result: Any = None
        error: Optional[str] = None
        try:
            result = await self.controller.run(name, work)
        except TaskAlreadyRunning as exc:
            self.log.warning(name, str(exc))
            return None
        except StopRequested:
            pass
        except Exception as exc:
            error = self._friendly(exc)
            self.log.error(name, error)
            if isinstance(exc, SelectorError):
                self.emitter.emit(EventKind.SELECTOR_FAILURE, message=error)
        self.emitter.emit(EventKind.TASK_FINISHED, task=name, result=result, error=error, state=self.controller.state.value)
        return result

    # --------------------------------------------------------------- browser
    def open_browser(self) -> "concurrent.futures.Future[Any]":
        async def go() -> None:
            try:
                await self.browser.start()
                self.emitter.emit(EventKind.BROWSER_STATUS, running=True, message="Browser open. Log in yourself with the QR code (scan from the TikTok phone app). Avoid repeated password attempts.")
                self.log.info("browser", "Browser opened. Log in to TikTok yourself in that window.")
            except RepostCleanerError as exc:
                self.log.error("browser", str(exc))
                self.emitter.emit(EventKind.BROWSER_STATUS, running=False, message=str(exc))

        return self._submit(go())

    def close_browser(self) -> "concurrent.futures.Future[Any]":
        async def go() -> None:
            await self.browser.stop()
            self.emitter.emit(EventKind.BROWSER_STATUS, running=False, logged_in=None, message="Browser closed.")
            self.log.info("browser", "Browser closed.")

        return self._submit(go())

    def check_login(self) -> "concurrent.futures.Future[Any]":
        async def go() -> Optional[bool]:
            try:
                if not self.browser.is_running:
                    raise BrowserNotReady("The browser is not open. Click 'Open Browser' first.")
                ok = await self.driver.is_logged_in()
            except Exception as exc:
                msg = self._friendly(exc)
                self.log.error("login", msg)
                self.emitter.emit(EventKind.BROWSER_STATUS, running=self.browser.is_running, logged_in=None, message=msg)
                return None
            self.emitter.emit(
                EventKind.BROWSER_STATUS, running=True, logged_in=ok, message="Logged in to TikTok." if ok else "Not logged in yet."
            )
            self.log.info("login", "Login detected." if ok else "Not logged in yet - log in inside the browser window.")
            return ok

        return self._submit(go())

    def logout(self) -> "concurrent.futures.Future[Any]":
        async def go() -> None:
            try:
                await self.browser.logout_local()
                self.log.info("session", "Logged out locally (browser cookies cleared).")
            except Exception as exc:
                self.log.error("session", self._friendly(exc))

        return self._submit(go())

    def clear_local_session(self) -> "concurrent.futures.Future[Any]":
        async def go() -> None:
            await self.browser.clear_local_session()
            self.log.info("session", "Local browser session deleted.")

        return self._submit(go())

    # ----------------------------------------------------------------- tasks
    def _busy(self) -> bool:
        if self.controller.is_active:
            self.log.warning("task", f"'{self.controller.task_name}' is still running. Stop it first.")
            return True
        return False

    def start_scan(self) -> Optional["concurrent.futures.Future[Any]"]:
        if self._busy():
            return None
        return self._submit(self._task("scan", self.scanner.scan))

    def start_capability_check(self) -> Optional["concurrent.futures.Future[Any]"]:
        if self._busy():
            return None

        async def work() -> Any:
            return await run_capability_check(self.driver, self.db, self.log, self.emitter, self.url_validator)

        return self._submit(self._task("check", work))

    def start_removal(self, video_ids: Sequence[str], confirmed: bool) -> Optional["concurrent.futures.Future[Any]"]:
        """``confirmed`` must come from an explicit user confirmation dialog."""
        if not confirmed:
            self.log.error("remove", "Removal refused: no user confirmation.")
            return None
        if self._busy():
            return None
        ids = list(video_ids)
        return self._submit(self._task("remove", lambda: self.remover.run(ids, confirmed=True)))

    def failed_ids(self) -> List[str]:
        """Only FAILED items are retryable. UNCERTAIN ones never are."""
        return [i.video_id for i in self.db.list_reposts([RepostStatus.FAILED])]

    def pending_ids(self) -> List[str]:
        return [i.video_id for i in self.db.list_reposts([RepostStatus.FOUND])]

    def retry_failed(self, confirmed: bool) -> Optional["concurrent.futures.Future[Any]"]:
        return self.start_removal(self.failed_ids(), confirmed)

    # -------------------------------------------------------------- controls
    def pause(self) -> None:
        self.controller.pause()
        if self.controller.is_active:
            self.log.info("control", "Pause requested - will pause at the next safe point.")

    def resume(self) -> None:
        self.controller.resume()
        if self.controller.is_active:
            self.log.info("control", "Resumed.")

    def stop(self) -> None:
        if self.controller.is_active:
            self.log.warning("control", "Stop requested - finishing the current safe step, then stopping.")
        self.controller.stop()

    # ------------------------------------------------------------- shutdown
    def shutdown(self) -> None:
        self.controller.stop()
        try:
            self.runner.submit(self.browser.stop()).result(timeout=8)
        except Exception:
            pass
        self.runner.shutdown()
        self.db.close()
