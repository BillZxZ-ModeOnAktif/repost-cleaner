"""PageDriver implementation on top of Playwright.

Only elements that are visible on the page are used - no internal TikTok APIs,
no request interception, no script injection beyond reading link attributes.
"""
from __future__ import annotations

import asyncio
import re
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urljoin, urlparse

from config.selectors import DEFAULT_BLOCKERS, DEFAULT_SELECTORS
from config.settings import Settings
from core.browser_manager import BrowserManager
from core.errors import BrowserNotReady, NotLoggedIn, SelectorError
from core.models import BlockerKind, RawItem, ShareMenuState
from utils.helpers import extract_video_id

try:  # playwright is only needed at runtime with a real browser
    from playwright.async_api import Error as PlaywrightError
    from playwright.async_api import TimeoutError as PlaywrightTimeout
except Exception:  # pragma: no cover
    class PlaywrightError(Exception):  # type: ignore[no-redef]
        pass

    class PlaywrightTimeout(PlaywrightError):  # type: ignore[no-redef]
        pass

_PROFILE_HREF = re.compile(r"/@([A-Za-z0-9_.\-]+)/?$")

_COLLECT_JS = """
(selector) => Array.from(document.querySelectorAll(selector)).map(a => {
    const img = a.querySelector('img');
    return {
        href: a.href || a.getAttribute('href') || '',
        title: ((a.getAttribute('title') || (img && img.alt) || a.innerText || '') + '').trim().slice(0, 300),
        thumb: img ? (img.currentSrc || img.src || '') : ''
    };
})
"""

_SCROLL_JS = """
() => {
    const el = document.scrollingElement || document.documentElement;
    const before = [el.scrollTop, el.scrollHeight];
    window.scrollBy(0, Math.round(window.innerHeight * 0.9));
    return el.scrollTop > before[0] || el.scrollHeight !== before[1];
}
"""

_SCOPE_TEXT_JS = """
(selector) => Array.from(document.querySelectorAll(selector))
    .filter(e => e.getClientRects().length > 0)
    .map(e => (e.innerText || '').trim())
    .join('\\n').slice(0, 20000)
"""


class PlaywrightDriver:
    def __init__(
        self,
        browser: BrowserManager,
        settings_provider: Callable[[], Settings],
        selectors: Optional[Dict[str, List[str]]] = None,
        blockers: Optional[Dict[str, Dict[str, List[str]]]] = None,
    ):
        self._browser = browser
        self._settings = settings_provider
        self.selectors = selectors or DEFAULT_SELECTORS
        self.blockers = blockers or DEFAULT_BLOCKERS
        self._page: Any = None
        self._username = ""

    # --------------------------------------------------------------- helpers
    async def _p(self) -> Any:
        self._page = await self._browser.get_page()
        return self._page

    def _timeout_ms(self) -> int:
        return int(self._settings().action_timeout * 1000)

    def _any(self, key: str) -> Any:
        """One locator matching *any* candidate selector for ``key``."""
        candidates = self.selectors.get(key) or []
        if not candidates:
            raise SelectorError(key, "No selector configured.")
        try:
            loc = self._page.locator(candidates[0])
            for extra in candidates[1:]:
                loc = loc.or_(self._page.locator(extra))
            return loc.first
        except PlaywrightError as exc:
            raise SelectorError(key, f"Invalid selector configuration: {exc}") from exc

    async def _visible(self, key: str, timeout_ms: Optional[int] = None) -> Optional[Any]:
        loc = self._any(key)
        try:
            await loc.wait_for(state="visible", timeout=timeout_ms if timeout_ms is not None else self._timeout_ms())
            return loc
        except PlaywrightTimeout:
            return None
        except PlaywrightError as exc:
            if "closed" in str(exc).lower():
                raise BrowserNotReady("The browser window was closed.") from exc
            raise SelectorError(key, str(exc).splitlines()[0]) from exc

    async def _visible_now(self, key: str) -> bool:
        loc = self._any(key)
        try:
            return bool(await loc.count()) and await loc.is_visible()
        except PlaywrightError:
            return False

    async def _settle(self, ms: int = 700) -> None:
        await asyncio.sleep(ms / 1000)

    # --------------------------------------------------------------- session
    async def _login_state(self) -> bool:
        either = self._any("login_button").or_(self._any("nav_profile")).first
        try:
            await either.wait_for(state="visible", timeout=self._timeout_ms())
        except PlaywrightTimeout:
            # Neither marker found (page layout may differ): fall back on the session cookie.
            return await self._browser.has_session()
        if await self._visible_now("nav_profile"):
            return True
        if await self._visible_now("login_button"):
            return False
        return await self._browser.has_session()

    async def is_logged_in(self) -> bool:
        page = await self._p()
        if not page.url.startswith(self._browser.base_url) and "tiktok.com" not in page.url:
            await page.goto(self._browser.base_url, wait_until="domcontentloaded")
        if await self._login_state():
            return True
        # The DOM may simply be stale (user just logged in): reload once and look again.
        await page.reload(wait_until="domcontentloaded")
        return await self._login_state()

    async def _find_username(self) -> str:
        """Username from the profile link, else the Settings field, else the current page URL."""
        nav = await self._visible("nav_profile", 3000)
        if nav is not None:
            href = (await nav.get_attribute("href") or "").split("?")[0]
            m = _PROFILE_HREF.search(href)
            if m:
                return m.group(1)
        configured = self._settings().tiktok_username
        if configured:
            return configured
        page = await self._p()
        path = urlparse(page.url).path
        m = _PROFILE_HREF.search(path)
        if m:
            return m.group(1)
        return ""

    async def open_own_profile(self) -> str:
        page = await self._p()
        username = await self._find_username()
        if not username:
            await page.goto(self._browser.base_url, wait_until="domcontentloaded")
            username = await self._find_username()
        if not username:
            raise NotLoggedIn(
                "Could not read your username from the page. Enter your TikTok username "
                "in Settings (field 'TikTok username'), then try again."
            )
        self._username = username
        await page.goto(urljoin(self._browser.base_url, f"@{self._username}"), wait_until="domcontentloaded")
        await self._settle(1000)
        return self._username

    async def is_own_profile(self) -> bool:
        await self._p()
        return await self._visible("edit_profile_button") is not None

    async def detect_blocker(self) -> Optional[BlockerKind]:
        page = await self._p()
        try:
            if await self._visible_now("login_button") and not await self._visible_now("nav_profile"):
                return BlockerKind.LOGIN_REQUIRED
            for kind_name, spec in self.blockers.items():
                for sel in spec.get("selectors", []):
                    loc = page.locator(sel).first
                    if await loc.count() and await loc.is_visible():
                        return BlockerKind(kind_name)
            scope = ", ".join(self.selectors.get("blocker_text_scope", []))
            text = (await page.evaluate(_SCOPE_TEXT_JS, scope)).lower() if scope else ""
            if text:
                for kind_name, spec in self.blockers.items():
                    if any(p.lower() in text for p in spec.get("text", [])):
                        return BlockerKind(kind_name)
        except PlaywrightError as exc:
            if "closed" in str(exc).lower():
                raise BrowserNotReady("The browser window was closed.") from exc
        return None

    # -------------------------------------------------------------- scanning
    async def open_reposts_tab(self) -> bool:
        tab = await self._visible("reposts_tab", 5000)
        if tab is None:
            return False
        await tab.click()
        await self._settle(1200)
        selected = await tab.get_attribute("aria-selected")
        return selected != "false"

    async def visible_items(self) -> List[RawItem]:
        page = await self._p()
        css = ", ".join(self.selectors.get("post_link", []))
        if not css:
            raise SelectorError("post_link", "No selector configured.")
        try:
            rows = await page.evaluate(_COLLECT_JS, css)
        except PlaywrightError as exc:
            raise SelectorError("post_link", str(exc).splitlines()[0]) from exc
        return [RawItem(url=r["href"], title=r.get("title", ""), thumbnail_url=r.get("thumb", "")) for r in rows if r.get("href")]

    async def scroll_for_more(self) -> bool:
        page = await self._p()
        # One viewport at a time - gradual, like a person scrolling.
        moved = await page.evaluate(_SCROLL_JS)
        await self._settle(500)
        return bool(moved)

    # --------------------------------------------------------------- removal
    async def open_video(self, url: str) -> None:
        page = await self._p()
        await page.goto(url, wait_until="domcontentloaded")
        await self._settle(1200)

    async def current_video_id(self) -> Optional[str]:
        page = await self._p()
        return extract_video_id(page.url)

    async def open_share_menu(self) -> ShareMenuState:
        await self._p()
        button = await self._visible("share_button")
        if button is None:
            return ShareMenuState.NO_MENU
        await button.click()
        either = self._any("remove_repost_control").or_(self._any("repost_control")).first
        try:
            await either.wait_for(state="visible", timeout=self._timeout_ms())
        except PlaywrightTimeout:
            return ShareMenuState.UNKNOWN
        if await self._visible_now("remove_repost_control"):
            return ShareMenuState.REMOVE_AVAILABLE
        if await self._visible_now("repost_control"):
            return ShareMenuState.REPOST_AVAILABLE
        return ShareMenuState.UNKNOWN

    async def click_remove_repost(self) -> None:
        await self._p()
        control = await self._visible("remove_repost_control", 3000)
        if control is None:
            raise SelectorError("remove_repost_control", "The 'Remove repost' control was not visible; nothing was clicked.")
        await control.click()
        await asyncio.sleep(self._settings().post_click_wait)

    async def close_menus(self) -> None:
        page = await self._p()
        try:
            await page.keyboard.press("Escape")
        except PlaywrightError:
            pass
