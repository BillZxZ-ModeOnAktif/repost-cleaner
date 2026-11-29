"""Playwright lifecycle: opens a *visible* browser with a persistent local profile.

The user logs in themselves inside that window. We never see or store the
password; cookies stay inside the browser profile folder on this machine.
Installed Edge/Chrome is used by default so no browser has to be bundled.
"""
from __future__ import annotations

import asyncio
import logging
import shutil
import sys
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from config.settings import BROWSER_CHOICES, TIKTOK_HOME, Settings, protect_dir
from core.errors import BrowserLaunchError, BrowserNotReady
from core.events import EventEmitter, EventKind

_log = logging.getLogger("repostcleaner.browser")

# settings key -> Playwright "channel" (None = Playwright's bundled Chromium)
CHANNELS = {"msedge": "msedge", "chrome": "chrome", "chromium": None}

# Cookie NAMES that indicate a signed-in TikTok session. Only the names are
# looked at; cookie values are never read, logged, stored or sent anywhere.
SESSION_COOKIE_NAMES = frozenset({"sessionid", "sessionid_ss", "sid_tt", "sid_guard"})
WATCH_INTERVAL = 2.0


async def _default_starter() -> Any:
    from playwright.async_api import async_playwright  # imported lazily

    return await async_playwright().start()


class BrowserManager:
    def __init__(
        self,
        profile_dir: Path,
        settings_provider: Callable[[], Settings],
        emitter: Optional[EventEmitter] = None,
        *,
        headless: bool = False,
        playwright_starter: Optional[Callable[[], Awaitable[Any]]] = None,
        base_url: str = TIKTOK_HOME,
    ):
        self.profile_dir = Path(profile_dir)
        self.base_url = base_url
        self._settings = settings_provider
        self._emitter = emitter
        self._headless = headless
        self._starter = playwright_starter or _default_starter
        self._pw: Any = None
        self._context: Any = None
        self._page: Any = None
        self._watcher: Optional["asyncio.Task[None]"] = None
        self._session_seen = False

    # ----------------------------------------------------------------- state
    @property
    def is_running(self) -> bool:
        return self._context is not None

    def _emit(self, **data: Any) -> None:
        if self._emitter:
            self._emitter.emit(EventKind.BROWSER_STATUS, **data)

    # ------------------------------------------------------------- lifecycle
    async def start(self) -> None:
        if self.is_running:
            return
        settings = self._settings()
        channel = CHANNELS.get(settings.browser)
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        protect_dir(self.profile_dir)
        try:
            self._pw = await self._starter()
            kwargs: dict = dict(
                user_data_dir=str(self.profile_dir),
                headless=self._headless,
                no_viewport=True,
                args=["--no-first-run", "--no-default-browser-check"],
            )
            if channel:
                kwargs["channel"] = channel
            if sys.platform == "win32":
                # Keep Chromium's sandbox on (Playwright disables it by default, which
                # makes Edge/Chrome show an "unsupported flag --no-sandbox" warning).
                kwargs["chromium_sandbox"] = True
            self._context = await self._pw.chromium.launch_persistent_context(**kwargs)
        except Exception as exc:
            await self._teardown()
            label = BROWSER_CHOICES.get(settings.browser, settings.browser)
            first_line = (str(exc).strip().splitlines() or [type(exc).__name__])[0]
            raise BrowserLaunchError(
                f"Could not start {label}. Install it or choose another browser in Settings. ({first_line})"
            ) from exc

        self._context.on("close", lambda *_: self._on_context_closed())
        pages = list(getattr(self._context, "pages", []) or [])
        self._page = pages[0] if pages else await self._context.new_page()
        try:
            await self._page.goto(self.base_url, wait_until="domcontentloaded")
        except Exception as exc:  # network hiccup: the browser is still usable
            _log.warning("initial navigation failed: %s", exc)
        self._session_seen = False
        self._watcher = asyncio.ensure_future(self._watch_session())
        self._emit(running=True, message="Browser opened. Log in with the QR code or phone/email (Google login is blocked in automated browsers).")

    async def has_session(self) -> bool:
        """True if the profile holds a TikTok session cookie (checks cookie names only)."""
        ctx = self._context
        if ctx is None:
            return False
        try:
            cookies = await ctx.cookies()
        except Exception:
            return False
        return any(c.get("name") in SESSION_COOKIE_NAMES for c in cookies)

    async def _watch_session(self) -> None:
        """Tell the UI as soon as the user finishes logging in (cookie appears)."""
        try:
            while self._context is not None:
                await asyncio.sleep(WATCH_INTERVAL)
                present = await self.has_session()
                if present != self._session_seen and self._context is not None:
                    self._session_seen = present
                    if present:
                        self._emit(running=True, logged_in=True, message="Login detected. You can start a scan now.")
                    else:
                        self._emit(running=True, logged_in=False, message="Logged out.")
        except asyncio.CancelledError:
            pass

    def _on_context_closed(self) -> None:
        # The user closed the browser window themselves.
        self._context = None
        self._page = None
        self._emit(running=False, logged_in=None, message="Browser was closed.")

    async def _teardown(self) -> None:
        watcher, self._watcher = self._watcher, None
        if watcher is not None and watcher is not asyncio.current_task():
            watcher.cancel()
        ctx, pw = self._context, self._pw
        self._context = None
        self._page = None
        self._pw = None
        if ctx is not None:
            try:
                await ctx.close()
            except Exception:
                pass
        if pw is not None:
            try:
                await pw.stop()
            except Exception:
                pass

    async def stop(self) -> None:
        was_running = self.is_running
        await self._teardown()
        if was_running:
            self._emit(running=False, logged_in=None, message="Browser closed.")

    async def get_page(self) -> Any:
        """Return a live page, creating one if the user closed the original tab."""
        if not self.is_running:
            raise BrowserNotReady("The browser is not open. Click 'Open Browser' first.")
        try:
            if self._page is None or self._page.is_closed():
                pages = [p for p in self._context.pages if not p.is_closed()]
                self._page = pages[-1] if pages else await self._context.new_page()
        except Exception as exc:
            raise BrowserNotReady("The browser window is no longer available.") from exc
        return self._page

    # ------------------------------------------------------ session handling
    async def logout_local(self) -> None:
        """Forget the login locally by deleting browser cookies and reloading.

        This does not revoke the session on TikTok's servers; use TikTok's own
        'Log out' menu for that. The local browser simply stops being signed in.
        """
        if not self.is_running:
            raise BrowserNotReady("The browser is not open.")
        await self._context.clear_cookies()
        try:
            page = await self.get_page()
            await page.goto(self.base_url, wait_until="domcontentloaded")
        except Exception:
            pass
        self._emit(running=True, logged_in=False, message="Local cookies cleared. You are logged out in this browser.")

    async def clear_local_session(self) -> None:
        """Close the browser and delete its whole profile folder."""
        await self.stop()
        shutil.rmtree(self.profile_dir, ignore_errors=True)
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        protect_dir(self.profile_dir)
        self._emit(running=False, logged_in=False, message="Local browser session deleted.")
