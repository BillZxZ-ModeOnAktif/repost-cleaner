"""In-memory fakes so no test ever touches a real TikTok account or browser."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from core.errors import SelectorError
from core.models import BlockerKind, RawItem, ShareMenuState


def vid(n: int) -> str:
    return str(7000000000000000000 + n)


def post_url(n: int, author: str = "creator", host: str = "www.tiktok.com") -> str:
    return f"https://{host}/@{author}/video/{vid(n)}"


class MockDriver:
    """Scriptable PageDriver. ``calls`` records every action for assertions."""

    def __init__(self, count: int = 10, page_size: int = 4, *, logged_in: bool = True, tab_available: bool = True, own_profile: bool = True):
        self.posts = [post_url(i) for i in range(count)]
        self.page_size = page_size
        self.loaded = page_size
        self.logged_in = logged_in
        self.tab_available = tab_available
        self.own_profile = own_profile
        self.reposted: Dict[str, bool] = {vid(i): True for i in range(count)}
        self.calls: List[Tuple[str, Any]] = []
        self.blocker_queue: List[Optional[BlockerKind]] = []
        self.duplicate_results = False
        self.extra_raw: List[RawItem] = []
        self.layout_broken = False                 # share menu never shows a repost control
        self.click_effect: Dict[str, str] = {}     # vid -> noop | unreadable | raise
        self.fail_open: Set[str] = set()
        self.redirect: Dict[str, str] = {}         # vid -> other vid the page "shows"
        self.on_click: Optional[Callable[[str], None]] = None
        self.open_delay = 0.0
        self.sparse_every = 1                      # new items appear only every Nth scroll (slow loading)
        self._scrolls = 0
        self._current: Optional[str] = None
        self._unreadable: Set[str] = set()

    # ---- helpers
    def clicks(self) -> List[str]:
        return [a for n, a in self.calls if n == "click"]

    def _record(self, name: str, arg: Any = None) -> None:
        self.calls.append((name, arg))

    # ---- session
    async def is_logged_in(self) -> bool:
        self._record("is_logged_in")
        return self.logged_in

    async def open_own_profile(self) -> str:
        self._record("open_own_profile")
        return "me"

    async def is_own_profile(self) -> bool:
        return self.own_profile

    async def detect_blocker(self) -> Optional[BlockerKind]:
        return self.blocker_queue.pop(0) if self.blocker_queue else None

    # ---- scanning
    async def open_reposts_tab(self) -> bool:
        self._record("open_reposts_tab")
        return self.tab_available

    async def visible_items(self) -> List[RawItem]:
        shown = [RawItem(url=u, title=f"title {i}", thumbnail_url=f"https://img/{i}.jpg") for i, u in enumerate(self.posts[: self.loaded])]
        if self.duplicate_results:
            shown = shown + shown
        return shown + list(self.extra_raw)

    async def scroll_for_more(self) -> bool:
        self._record("scroll")
        self._scrolls += 1
        if self.loaded >= len(self.posts):
            return False                            # at the bottom: nothing moved
        if self._scrolls % self.sparse_every == 0:
            self.loaded = min(len(self.posts), self.loaded + self.page_size)
        return True

    # ---- removal
    async def open_video(self, url: str) -> None:
        self._record("open_video", url)
        if self.open_delay:
            await asyncio.sleep(self.open_delay)
        found = url.rstrip("/").split("/")[-1]
        if found in self.fail_open:
            raise RuntimeError("navigation failed")
        self._current = found

    async def current_video_id(self) -> Optional[str]:
        if self._current is None:
            return None
        return self.redirect.get(self._current, self._current)

    async def open_share_menu(self) -> ShareMenuState:
        self._record("open_share_menu")
        cur = self._current
        if self.layout_broken:
            return ShareMenuState.UNKNOWN
        if cur in self._unreadable:
            return ShareMenuState.UNKNOWN
        return ShareMenuState.REMOVE_AVAILABLE if self.reposted.get(cur, False) else ShareMenuState.REPOST_AVAILABLE

    async def click_remove_repost(self) -> None:
        cur = self._current
        self._record("click", cur)
        effect = self.click_effect.get(cur, "normal")
        if self.on_click:
            self.on_click(cur)
        if effect == "raise":
            raise RuntimeError("click crashed")
        if effect == "missing":
            raise SelectorError("remove_repost_control", "gone")
        if effect == "noop":
            return
        self.reposted[cur] = False
        if effect == "unreadable":
            self._unreadable.add(cur)

    async def close_menus(self) -> None:
        self._record("close_menus")


class MockBrowser:
    """Implements the BrowserLike protocol used by AppService."""

    def __init__(self) -> None:
        self.running = False
        self.events: List[str] = []

    @property
    def is_running(self) -> bool:
        return self.running

    async def start(self) -> None:
        self.running = True
        self.events.append("start")

    async def stop(self) -> None:
        self.running = False
        self.events.append("stop")

    async def logout_local(self) -> None:
        self.events.append("logout")

    async def clear_local_session(self) -> None:
        self.running = False
        self.events.append("clear")
