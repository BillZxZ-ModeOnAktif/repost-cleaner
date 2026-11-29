"""Removal workflow: confirmation, verification, uncertain handling, safety stops."""
import asyncio

import pytest

from conftest import run
from core.errors import ConfirmationRequired
from core.events import EventKind
from core.models import BlockerKind, RepostStatus
from core.repost_manager import run_capability_check
from core.task_controller import TaskState
from mocks import MockDriver, vid
from utils.helpers import is_tiktok_post_url


def scanned(core, n=5, **kw):
    c = core(MockDriver(count=n, page_size=n), **kw)
    run(c.scanner.scan())
    return c


def ids(n):
    return [vid(i) for i in range(n)]


def test_refuses_to_run_without_confirmation(core):
    c = scanned(core)
    with pytest.raises(ConfirmationRequired):
        run(c.remover.run(ids(2), confirmed=False))
    assert c.driver.clicks() == []


def test_successful_removal_is_verified_from_the_page(core):
    c = scanned(core, 3)
    summary = run(c.remover.run(ids(3), confirmed=True))
    assert summary.removed == 3 and summary.failed == 0 and summary.uncertain == 0
    assert all(c.db.get_repost(i).status == RepostStatus.REMOVED for i in ids(3))
    assert len(c.driver.clicks()) == 3
    assert not any(c.driver.reposted[i] for i in ids(3))


def test_one_item_at_a_time_in_order(core):
    c = scanned(core, 3)
    run(c.remover.run(ids(3), confirmed=True))
    assert c.driver.clicks() == ids(3)


def test_click_that_has_no_effect_is_not_counted_as_success(core):
    c = scanned(core, 2)
    c.driver.click_effect[vid(0)] = "noop"
    summary = run(c.remover.run(ids(1), confirmed=True))
    assert summary.removed == 0 and summary.failed == 1
    assert c.db.get_repost(vid(0)).status == RepostStatus.FAILED


def test_unreadable_page_after_click_is_uncertain_and_never_retried(core):
    c = scanned(core, 2)
    c.driver.click_effect[vid(0)] = "unreadable"
    summary = run(c.remover.run(ids(1), confirmed=True))
    assert summary.uncertain == 1
    assert c.db.get_repost(vid(0)).status == RepostStatus.UNCERTAIN
    clicks_before = len(c.driver.clicks())
    again = run(c.remover.run([vid(0)], confirmed=True))      # explicit second attempt
    assert again.total == 0 and again.skipped == 1
    assert len(c.driver.clicks()) == clicks_before


def test_exception_during_click_is_uncertain_not_failed(core):
    c = scanned(core, 1)
    c.driver.click_effect[vid(0)] = "raise"
    run(c.remover.run(ids(1), confirmed=True))
    assert c.db.get_repost(vid(0)).status == RepostStatus.UNCERTAIN


def test_missing_control_at_click_time_is_a_safe_failure(core):
    c = scanned(core, 1)
    c.driver.click_effect[vid(0)] = "missing"
    run(c.remover.run(ids(1), confirmed=True))
    assert c.db.get_repost(vid(0)).status == RepostStatus.FAILED


def test_verification_navigation_error_is_uncertain(core):
    c = scanned(core, 1)
    original = c.driver.open_video
    calls = {"n": 0}

    async def flaky(url):
        calls["n"] += 1
        if calls["n"] >= 2:          # second open = verification step
            raise RuntimeError("net down")
        await original(url)

    c.driver.open_video = flaky
    run(c.remover.run(ids(1), confirmed=True))
    assert c.db.get_repost(vid(0)).status == RepostStatus.UNCERTAIN


def test_page_showing_a_different_video_is_never_clicked(core):
    c = scanned(core, 1)
    c.driver.redirect[vid(0)] = vid(99)
    run(c.remover.run(ids(1), confirmed=True))
    assert c.driver.clicks() == []
    assert c.db.get_repost(vid(0)).status == RepostStatus.FAILED


def test_tampered_stored_url_is_never_opened(core):
    c = scanned(core, 1)
    c.db._conn.execute("UPDATE reposts SET url=? WHERE video_id=?", ("https://evil.example.com/@a/video/" + vid(0), vid(0)))
    c.db._conn.commit()
    run(c.remover.run(ids(1), confirmed=True))
    assert not any(n == "open_video" for n, _ in c.driver.calls)
    assert c.driver.clicks() == []


def test_already_not_reposted_is_marked_removed_without_clicking(core):
    c = scanned(core, 1)
    c.driver.reposted[vid(0)] = False
    run(c.remover.run(ids(1), confirmed=True))
    assert c.driver.clicks() == []
    assert c.db.get_repost(vid(0)).status == RepostStatus.REMOVED


def test_retry_failed_only_touches_failed_items(core):
    c = scanned(core, 3)
    c.driver.click_effect[vid(0)] = "noop"
    c.driver.click_effect[vid(1)] = "unreadable"
    run(c.remover.run(ids(3), confirmed=True))
    st = {i: c.db.get_repost(i).status for i in ids(3)}
    assert st[vid(0)] == RepostStatus.FAILED and st[vid(1)] == RepostStatus.UNCERTAIN and st[vid(2)] == RepostStatus.REMOVED
    c.driver.click_effect[vid(0)] = "normal"
    failed = [i.video_id for i in c.db.list_reposts([RepostStatus.FAILED])]
    assert failed == [vid(0)]
    run(c.remover.run(failed, confirmed=True))
    assert c.db.get_repost(vid(0)).status == RepostStatus.REMOVED
    assert c.db.get_repost(vid(1)).status == RepostStatus.UNCERTAIN


def test_stop_between_items_leaves_the_rest_untouched(core):
    c = scanned(core, 5)
    c.driver.on_click = lambda cur: c.ctl.stop() if cur == vid(1) else None

    async def go():
        return await c.ctl.run("remove", lambda: c.remover.run(ids(5), confirmed=True))

    summary = run(go())
    assert summary is not None and summary.stopped and summary.removed == 2
    st = [c.db.get_repost(i).status for i in ids(5)]
    assert st[0] == RepostStatus.REMOVED
    assert st[1] == RepostStatus.REMOVED          # the in-flight item was finished and verified
    assert st[2:] == [RepostStatus.FOUND] * 3     # nothing after it was touched
    assert c.ctl.state == TaskState.STOPPED
    assert len(c.driver.clicks()) == 2


def test_pause_waits_and_resume_continues(core):
    c = scanned(core, 3)
    c.driver.open_delay = 0.002

    async def go():
        task = asyncio.create_task(c.ctl.run("remove", lambda: c.remover.run(ids(3), confirmed=True)))
        await asyncio.sleep(0.003)
        c.ctl.pause()
        await asyncio.sleep(0.15)
        done_while_paused = len(c.driver.clicks())
        assert c.ctl.state == TaskState.PAUSED
        await asyncio.sleep(0.1)
        assert len(c.driver.clicks()) == done_while_paused   # no progress while paused
        c.ctl.resume()
        return await asyncio.wait_for(task, timeout=3), done_while_paused

    summary, paused_at = run(go())
    assert summary.removed == 3 and paused_at < 3


def test_captcha_halts_automation_until_user_resumes(core):
    c = scanned(core, 2)
    c.driver.blocker_queue = [BlockerKind.CAPTCHA]

    async def go():
        task = asyncio.create_task(c.ctl.run("remove", lambda: c.remover.run(ids(2), confirmed=True)))
        await asyncio.sleep(0.1)
        assert c.ctl.state == TaskState.BLOCKED
        assert c.driver.clicks() == []                       # nothing happened while blocked
        c.ctl.resume()
        return await asyncio.wait_for(task, timeout=3)

    summary = run(go())
    assert summary.removed == 2
    kinds = [e.kind for e in c.events]
    assert EventKind.BLOCKED in kinds and EventKind.UNBLOCKED in kinds


def test_blocker_seen_during_verification_marks_uncertain(core):
    c = scanned(core, 1)
    original = c.driver.click_remove_repost

    async def click_then_block():
        await original()
        c.driver.blocker_queue = [BlockerKind.RATE_LIMIT]

    c.driver.click_remove_repost = click_then_block
    # after the item the loop's guard would block waiting for the user; stop it
    async def go():
        task = asyncio.create_task(c.ctl.run("remove", lambda: c.remover.run(ids(1), confirmed=True)))
        await task

    run(go())
    assert c.db.get_repost(vid(0)).status == RepostStatus.UNCERTAIN


def test_consecutive_failures_stop_the_run_and_flag_layout_change(core):
    c = scanned(core, 8, max_consecutive_failures=3)
    c.driver.layout_broken = True
    summary = run(c.remover.run(ids(8), confirmed=True))
    assert summary.failed == 3
    assert len(c.driver.clicks()) == 0
    assert "layout" in summary.reason.lower()
    assert any(e.kind == EventKind.SELECTOR_FAILURE for e in c.events)
    assert c.db.get_repost(vid(5)).status == RepostStatus.FOUND


def test_removal_progress_events(core):
    c = scanned(core, 2)
    run(c.remover.run(ids(2), confirmed=True))
    prog = [e.data for e in c.events if e.kind == EventKind.REMOVAL_PROGRESS]
    assert prog[-1]["done"] == 2 and prog[-1]["removed"] == 2


def test_unknown_and_already_removed_ids_are_skipped(core):
    c = scanned(core, 2)
    run(c.remover.run([vid(0)], confirmed=True))
    summary = run(c.remover.run([vid(0), "123"], confirmed=True))
    assert summary.total == 0 and summary.skipped == 2


def test_capability_check_is_read_only(core):
    c = scanned(core, 2)
    report = run(run_capability_check(c.driver, c.db, c.log, c.emitter, is_tiktok_post_url))
    assert report.ok and report.remove_control is True
    assert c.driver.clicks() == []


def test_capability_check_explains_missing_tab(core):
    c = core(MockDriver(tab_available=False))
    report = run(run_capability_check(c.driver, c.db, c.log, c.emitter, is_tiktok_post_url))
    assert not report.ok and any("Reposts tab" in n for n in report.notes)
