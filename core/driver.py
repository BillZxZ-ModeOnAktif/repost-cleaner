"""The contract between workflow logic (scanner / remover) and the browser.

Workflow code only talks to this protocol. The real implementation drives
Playwright (``core/playwright_driver.py``); tests use an in-memory fake. That
keeps all safety rules testable without touching a real TikTok account.
"""
from __future__ import annotations

from typing import List, Optional, Protocol

from core.models import BlockerKind, RawItem, ShareMenuState


class PageDriver(Protocol):
    # ---- session / profile ------------------------------------------------
    async def is_logged_in(self) -> bool: ...

    async def open_own_profile(self) -> str:
        """Navigate to the logged-in user's profile; return the username.
        Raises NotLoggedIn if it cannot be determined."""

    async def is_own_profile(self) -> bool:
        """True only if the page proves it is the user's own profile
        (e.g. an 'Edit profile' control is present)."""

    async def detect_blocker(self) -> Optional[BlockerKind]: ...

    # ---- scanning ---------------------------------------------------------
    async def open_reposts_tab(self) -> bool:
        """Activate the Reposts tab. False if the tab is not available."""

    async def visible_items(self) -> List[RawItem]: ...

    async def scroll_for_more(self) -> bool:
        """Scroll down by roughly one viewport. Returns True if the page moved or
        grew (i.e. we are not stuck at the bottom), False if nothing changed."""

    # ---- removal (single item) -------------------------------------------
    async def open_video(self, url: str) -> None: ...

    async def current_video_id(self) -> Optional[str]: ...

    async def open_share_menu(self) -> ShareMenuState:
        """Open the share menu and report which repost control is shown.
        Never changes anything on TikTok."""

    async def click_remove_repost(self) -> None:
        """Click the visible 'Remove repost' control. Raises SelectorError if the
        control is not there (nothing was clicked)."""

    async def close_menus(self) -> None: ...
