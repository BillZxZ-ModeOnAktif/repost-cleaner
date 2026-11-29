"""Read-only scan of the user's own Reposts tab. Changes nothing on TikTok."""
from __future__ import annotations

from typing import Callable, Dict, List

from config.settings import Settings
from core.driver import PageDriver
from core.errors import NotLoggedIn, ProfileMismatch
from core.events import EventEmitter, EventKind
from core.guard import safe_checkpoint
from core.models import RepostItem, ScanResult
from core.task_controller import TaskController
from database.database import Database
from utils.helpers import jitter, parse_post_url
from utils.logger import ActivityLog


class TikTokScanner:
    def __init__(
        self,
        driver: PageDriver,
        db: Database,
        settings_provider: Callable[[], Settings],
        controller: TaskController,
        log: ActivityLog,
        emitter: EventEmitter,
        url_validator: Callable[[str], bool],
    ):
        self._driver = driver
        self._db = db
        self._settings = settings_provider
        self._ctl = controller
        self._log = log
        self._emit = emitter
        self._valid = url_validator

    async def _guard(self) -> None:
        await safe_checkpoint(self._ctl, self._driver, self._log, self._emit)

    async def scan(self) -> ScanResult:
        cfg = self._settings()
        result = ScanResult()
        self._log.info("scan", "Scan started (read-only).")

        await self._guard()
        if not await self._driver.is_logged_in():
            raise NotLoggedIn("You are not logged in. Open the browser, log in to TikTok, then scan again.")
        username = await self._driver.open_own_profile()
        await self._guard()
        if not await self._driver.is_own_profile():
            raise ProfileMismatch(
                f"The page for @{username} could not be confirmed as YOUR profile (no 'Edit profile' control). Scan aborted."
            )
        self._log.info("scan", f"Own profile confirmed: @{username}")

        if not await self._driver.open_reposts_tab():
            result.tab_available = False
            result.reason = "No Reposts tab found on your profile in this browser."
            self._log.warning("scan", result.reason + " TikTok may not show it on the web, or the layout changed - check manually.")
            return result

        seen: Dict[str, RepostItem] = {}
        idle = 0        # rounds with nothing new while the page could not scroll further (= end of list)
        drift = 0       # rounds with nothing new while the page was still moving (slow loading)
        moved = True
        while True:
            await self._guard()
            batch: List[RepostItem] = []
            for raw in await self._driver.visible_items():
                post = parse_post_url(raw.url)
                if post is None or not self._valid(post.url):
                    continue  # identity cannot be established -> never recorded
                if post.video_id in seen:
                    continue  # duplicate within this scan
                item = RepostItem(
                    video_id=post.video_id,
                    url=post.url,
                    title=raw.title,
                    author=post.author,
                    thumbnail_url=raw.thumbnail_url,
                )
                seen[post.video_id] = item
                batch.append(item)

            if batch:
                result.new_items += self._db.add_scanned(batch)
                idle = drift = 0
            elif moved:
                drift += 1
            else:
                idle += 1
            result.seen = len(seen)
            self._emit.emit(
                EventKind.SCAN_PROGRESS, seen=result.seen, new=result.new_items, rounds=result.rounds, message=f"{result.seen} reposts found"
            )

            if idle >= cfg.scan_max_idle_rounds:
                result.complete = True
                result.reason = "Reached the end of the list."
                break
            if drift >= cfg.scan_max_idle_rounds * 6:
                result.reason = f"Stopped: {drift} scrolls in a row without any new item. Run the scan again if you expect more."
                break
            if result.seen >= cfg.scan_max_items:
                result.reason = f"Stopped at the configured limit of {cfg.scan_max_items} items."
                break

            moved = await self._driver.scroll_for_more()
            await self._ctl.sleep(jitter(cfg.scan_delay_min, cfg.scan_delay_max))
            result.rounds += 1

        if result.complete and result.seen > 0:
            stats = self._db.reconcile_full_scan(set(seen))
            if any(stats.values()):
                self._log.info("scan", f"Reconciled with previous data: {stats}")
        elif result.complete:
            self._log.warning(
                "scan", "The Reposts tab showed no items (or did not load). Stored data was left untouched; check the browser."
            )
        self._log.success("scan", f"Scan finished: {result.seen} reposts, {result.new_items} new. {result.reason}")
        return result
