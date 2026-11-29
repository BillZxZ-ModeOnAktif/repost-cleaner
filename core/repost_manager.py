"""Removal workflow and the read-only capability check.

Safety rules enforced here (each one has a test):

* nothing runs without ``confirmed=True``;
* one item at a time, with a configurable randomised delay between items;
* an item is only touched if its URL parses to the exact stored video id AND the
  page that opens reports the same id;
* the click happens only when TikTok's own visible "Remove repost" control is
  shown; a click is never counted as success - the result is verified by
  re-opening the page and reading which control TikTok now offers;
* an unclear outcome becomes ``UNCERTAIN`` and is never retried automatically;
* CAPTCHA / limits / checkpoints pause everything until the user resumes;
* repeated consecutive failures stop the run ("layout probably changed").
"""
from __future__ import annotations

from typing import Callable, List, Optional, Sequence, Tuple

from config.settings import Settings
from core.driver import PageDriver
from core.errors import ConfirmationRequired, SelectorError, StopRequested
from core.events import EventEmitter, EventKind
from core.guard import safe_checkpoint
from core.models import (
    SELECTABLE_STATUSES,
    CapabilityReport,
    RemovalSummary,
    RepostItem,
    RepostStatus,
    ShareMenuState,
)
from core.task_controller import TaskController
from database.database import Database
from utils.helpers import extract_video_id, jitter, truncate
from utils.logger import ActivityLog

# outcome tags used internally
_OK, _FAILED, _UNCERTAIN = "ok", "failed", "uncertain"


class RepostRemover:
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

    # ------------------------------------------------------------------ run
    async def run(self, video_ids: Sequence[str], confirmed: bool) -> RemovalSummary:
        if not confirmed:
            raise ConfirmationRequired("Removal needs explicit confirmation from the user.")
        cfg = self._settings()
        summary = RemovalSummary()

        items: List[RepostItem] = []
        for vid in dict.fromkeys(video_ids):  # de-duplicate, keep order
            item = self._db.get_repost(vid)
            if item is None or item.status not in SELECTABLE_STATUSES:
                summary.skipped += 1  # removed / uncertain / unknown ids are never processed
                continue
            items.append(item)
        summary.total = len(items)
        if not items:
            summary.reason = "Nothing eligible to process."
            self._log.warning("remove", summary.reason)
            return summary

        self._log.info("remove", f"Removal started for {len(items)} repost(s), one at a time.")
        consecutive = 0
        selector_streak = 0
        try:
            for index, item in enumerate(items):
                await safe_checkpoint(self._ctl, self._driver, self._log, self._emit)
                outcome, selector_problem = await self._process(item)
                if outcome == _OK:
                    summary.removed += 1
                    consecutive = selector_streak = 0
                else:
                    consecutive += 1
                    selector_streak = selector_streak + 1 if selector_problem else 0
                    if outcome == _FAILED:
                        summary.failed += 1
                    else:
                        summary.uncertain += 1
                self._emit.emit(
                    EventKind.REMOVAL_PROGRESS,
                    done=index + 1,
                    total=len(items),
                    removed=summary.removed,
                    failed=summary.failed,
                    uncertain=summary.uncertain,
                )
                if consecutive >= cfg.max_consecutive_failures:
                    if selector_streak >= cfg.max_consecutive_failures:
                        summary.reason = (
                            "TikTok's page no longer matches the expected layout (controls not found "
                            f"{selector_streak}x in a row). Check the page manually and update selectors.json."
                        )
                        self._emit.emit(EventKind.SELECTOR_FAILURE, message=summary.reason)
                    else:
                        summary.reason = f"{consecutive} failures in a row - stopped to be safe. Check the browser manually."
                    self._log.error("remove", summary.reason)
                    break
                if index < len(items) - 1:
                    await self._ctl.sleep(jitter(cfg.process_delay_min, cfg.process_delay_max))
        except StopRequested:
            summary.stopped = True
            summary.reason = "Stopped by user. Remaining items were left untouched."
            self._log.warning("remove", summary.reason)

        self._log.success(
            "remove",
            f"Removal finished: {summary.removed} removed, {summary.failed} failed, {summary.uncertain} need manual check.",
        )
        return summary

    # ------------------------------------------------------------ one item
    def _set(self, item: RepostItem, status: RepostStatus, message: str) -> None:
        self._db.set_status(item.video_id, status, "" if status == RepostStatus.REMOVED else message)
        level = {"removed": "success", "failed": "error", "uncertain": "warning"}.get(status.value, "info")
        self._log.log(level, "remove", f"{status.label}: {message}" if message else status.label, item.video_id)

    async def _process(self, item: RepostItem) -> Tuple[str, bool]:
        """Returns (outcome, was_selector_problem)."""
        label = truncate(item.title, 60) or item.video_id

        # 1) identity must be provable from the stored URL itself
        if not self._valid(item.url) or extract_video_id(item.url) != item.video_id:
            self._set(item, RepostStatus.FAILED, "Identity could not be confirmed from the stored URL - skipped, nothing clicked.")
            return _FAILED, False

        # 2) open + check (no changes yet)
        try:
            await self._driver.open_video(item.url)
            page_id = await self._driver.current_video_id()
            if page_id != item.video_id:
                self._set(item, RepostStatus.FAILED, f"Opened page is video {page_id}, expected {item.video_id} - nothing clicked.")
                return _FAILED, False
            state = await self._driver.open_share_menu()
        except StopRequested:
            raise
        except Exception as exc:
            self._set(item, RepostStatus.FAILED, f"Could not open the video ({type(exc).__name__}); nothing clicked.")
            return _FAILED, False

        if state == ShareMenuState.REPOST_AVAILABLE:
            # TikTok itself offers "Repost" -> it is already not reposted.
            await self._driver.close_menus()
            self._set(item, RepostStatus.REMOVED, "Already not reposted according to the page.")
            return _OK, False
        if state != ShareMenuState.REMOVE_AVAILABLE:
            await self._driver.close_menus()
            what = "share button" if state == ShareMenuState.NO_MENU else "'Remove repost' control"
            self._set(item, RepostStatus.FAILED, f"Could not find the {what} - page layout may have changed. Nothing clicked ({label}).")
            return _FAILED, True

        # 3) last chance to honour Pause/Stop - still nothing has been clicked
        try:
            await self._ctl.checkpoint()
        except StopRequested:
            await self._driver.close_menus()
            raise

        # 4) the click (point of no return) ...
        try:
            await self._driver.click_remove_repost()
        except SelectorError as exc:
            self._set(item, RepostStatus.FAILED, str(exc))
            return _FAILED, True
        except Exception as exc:
            self._set(item, RepostStatus.UNCERTAIN, f"Error during the click ({type(exc).__name__}); result unknown - check manually.")
            return _UNCERTAIN, False

        # 5) ... and verification from the page (never trust the click itself)
        try:
            await self._driver.open_video(item.url)
            blocker = await self._driver.detect_blocker()
            if blocker is not None:
                self._set(item, RepostStatus.UNCERTAIN, f"{blocker.message} Could not verify - check manually.")
                return _UNCERTAIN, False
            after = await self._driver.open_share_menu()
            await self._driver.close_menus()
        except Exception as exc:
            self._set(item, RepostStatus.UNCERTAIN, f"Clicked, but verification failed ({type(exc).__name__}); check manually.")
            return _UNCERTAIN, False

        if after == ShareMenuState.REPOST_AVAILABLE:
            self._set(item, RepostStatus.REMOVED, f"Verified from the page ({label}).")
            return _OK, False
        if after == ShareMenuState.REMOVE_AVAILABLE:
            self._set(item, RepostStatus.FAILED, "Still reposted after the click according to the page.")
            return _FAILED, False
        self._set(item, RepostStatus.UNCERTAIN, "Clicked, but the page state could not be read afterwards; check manually.")
        return _UNCERTAIN, False


# ----------------------------------------------------------- capability check
async def run_capability_check(
    driver: PageDriver,
    db: Database,
    log: ActivityLog,
    emitter: EventEmitter,
    url_validator: Callable[[str], bool],
    candidate_url: Optional[str] = None,
) -> CapabilityReport:
    """Read-only dry run of every step except the click on 'Remove repost'."""
    report = CapabilityReport()
    log.info("check", "Capability check started (read-only, nothing will be changed).")
    try:
        report.logged_in = await driver.is_logged_in()
        if not report.logged_in:
            report.notes.append("Not logged in to TikTok in this browser.")
            return report
        username = await driver.open_own_profile()
        report.own_profile = await driver.is_own_profile()
        report.notes.append(f"Own profile: @{username}" if report.own_profile else "Profile not confirmed as your own ('Edit profile' control missing).")
        if not report.own_profile:
            return report
        report.reposts_tab = await driver.open_reposts_tab()
        if not report.reposts_tab:
            report.notes.append("No Reposts tab found. TikTok may not offer it on the web for this account/browser.")
            return report
        valid = [i for i in await driver.visible_items() if url_validator(i.url)]
        report.items_visible = len(valid)
        if not valid:
            report.notes.append("The Reposts tab shows no items (empty, not loaded yet, or selectors outdated).")
            return report
        url = candidate_url or valid[0].url
        await driver.open_video(url)
        state = await driver.open_share_menu()
        await driver.close_menus()
        if state == ShareMenuState.REMOVE_AVAILABLE:
            report.remove_control = True
            report.notes.append("'Remove repost' control found on a reposted video (not clicked).")
        elif state == ShareMenuState.REPOST_AVAILABLE:
            report.remove_control = None
            report.notes.append("The page offers 'Repost' for that video, so it could not be used to test the remove control.")
        else:
            report.remove_control = False
            report.notes.append("Share menu opened but no 'Remove repost' control was found - TikTok Web may not support it for this account.")
    except Exception as exc:
        report.notes.append(f"Check aborted: {type(exc).__name__}: {exc}")
    finally:
        for note in report.notes:
            log.log("success" if report.ok else "warning", "check", note)
        emitter.emit(EventKind.CAPABILITY_REPORT, ok=report.ok, notes=list(report.notes))
    return report
