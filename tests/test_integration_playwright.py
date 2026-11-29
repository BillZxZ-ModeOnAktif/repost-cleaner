"""PlaywrightDriver + BrowserManager + workflow against a REAL Chromium and a LOCAL fake TikTok.

Skipped automatically when Chromium cannot be launched. These tests validate the
driver mechanics (selectors, scrolling, share menu, verification by reloading);
they do NOT validate the real tiktok.com markup.
"""
import asyncio
import time

import pytest

from config.settings import get_paths
from conftest import fast_settings
from core.app_service import AppService
from core.browser_manager import BrowserManager
from core.models import BlockerKind, RepostStatus, ShareMenuState
from core.playwright_driver import PlaywrightDriver
from fake_tiktok import DECOY_IDS, FakeTikTok
from utils.helpers import make_url_validator


def _chromium_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            b = p.chromium.launch()
            b.close()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _chromium_available(), reason="Chromium not available for Playwright")


@pytest.fixture
def stack(tmp_path):
    site = FakeTikTok(n=14).start()
    cfg = fast_settings(browser="chromium", action_timeout=4.0, post_click_wait=0.1)
    bm = BrowserManager(tmp_path / "profile", lambda: cfg, headless=True, base_url=site.base)
    driver = PlaywrightDriver(bm, lambda: cfg)
    svc = AppService(get_paths(tmp_path / "data"), browser=bm, driver=driver, url_validator=make_url_validator(["127.0.0.1"]))
    svc._settings = cfg
    yield site, svc, driver
    svc.shutdown()
    site.stop()


def wait_idle(svc, timeout=60):
    end = time.time() + timeout
    time.sleep(0.2)
    while time.time() < end:
        if not svc.controller.is_active:
            return
        time.sleep(0.05)
    raise AssertionError("task did not finish in time")


def run_on_loop(svc, coro):
    return svc.runner.submit(coro).result(60)


def test_login_detection_real_browser(stack):
    site, svc, driver = stack
    site.state.logged_in = False
    svc.open_browser().result(30)
    assert svc.check_login().result(30) is False        # login button visible
    site.state.logged_in = True                          # user logs in inside the browser window...
    assert svc.check_login().result(30) is True          # ...page is stale; one reload confirms it
    assert svc.check_login().result(30) is True


def test_scan_reads_reposts_tab_with_infinite_scroll_and_ignores_the_videos_tab(stack):
    site, svc, _ = stack
    svc.open_browser().result(30)
    svc.start_scan().result(60)
    wait_idle(svc)
    got = {r.video_id for r in svc.db.list_reposts()}
    assert got == set(site.state.ids)                    # all 14, collected across several scrolls
    assert not got & set(DECOY_IDS)                       # the user's own videos were never recorded
    assert all(r.thumbnail_url.startswith("data:") and r.title.startswith("Title") for r in svc.db.list_reposts())


def test_missing_reposts_tab_is_handled(stack):
    site, svc, _ = stack
    site.state.has_repost_tab = False
    svc.open_browser().result(30)
    svc.start_scan().result(60)
    wait_idle(svc)
    assert svc.counts()["total"] == 0
    assert any("No Reposts tab" in r["message"] for r in svc.db.list_activity())


def test_capability_check_real_browser_is_read_only(stack):
    site, svc, _ = stack
    svc.open_browser().result(30)
    svc.start_capability_check().result(60)
    wait_idle(svc)
    assert site.state.removed_calls == []
    assert all(site.state.reposted.values())
    assert any("Remove repost' control found" in r["message"] for r in svc.db.list_activity())


def test_removal_is_verified_by_reloading_the_page(stack):
    site, svc, _ = stack
    svc.open_browser().result(30)
    svc.start_scan().result(60)
    wait_idle(svc)
    chosen = site.state.ids[:3]
    svc.start_removal(chosen, confirmed=True).result(120)
    wait_idle(svc, 120)
    assert site.state.removed_calls == chosen              # one at a time, in order
    for vid in chosen:
        assert svc.db.get_repost(vid).status == RepostStatus.REMOVED
        assert site.state.reposted[vid] is False
    for vid in site.state.ids[3:]:
        assert svc.db.get_repost(vid).status == RepostStatus.FOUND and site.state.reposted[vid]


def test_click_without_effect_is_not_reported_as_success(stack):
    site, svc, _ = stack
    svc.open_browser().result(30)
    svc.start_scan().result(60)
    wait_idle(svc)
    victim = site.state.ids[0]
    site.state.noop_remove.add(victim)                     # server swallows the click
    svc.start_removal([victim], confirmed=True).result(60)
    wait_idle(svc)
    assert site.state.removed_calls == [victim]
    assert svc.db.get_repost(victim).status == RepostStatus.FAILED
    assert "Still reposted" in svc.db.get_repost(victim).error


def test_rescan_after_removal_shows_only_remaining_items(stack):
    site, svc, _ = stack
    svc.open_browser().result(30)
    svc.start_scan().result(60)
    wait_idle(svc)
    svc.start_removal(site.state.ids[:2], confirmed=True).result(60)
    wait_idle(svc)
    svc.start_scan().result(60)
    wait_idle(svc)
    assert svc.counts()["pending"] == 12 and svc.counts()["removed"] == 2


def test_share_menu_state_and_blocker_detection(stack):
    site, svc, driver = stack
    svc.open_browser().result(30)

    async def go():
        base = site.base
        await driver.open_video(f"{base}@creator/video/{site.state.ids[0]}")
        assert await driver.current_video_id() == site.state.ids[0]
        assert await driver.open_share_menu() == ShareMenuState.REMOVE_AVAILABLE
        site.state.reposted[site.state.ids[1]] = False
        await driver.open_video(f"{base}@creator/video/{site.state.ids[1]}")
        assert await driver.open_share_menu() == ShareMenuState.REPOST_AVAILABLE
        page = await driver._browser.get_page()
        await page.goto(base + "blocked/rate")
        rate = await driver.detect_blocker()
        await page.goto(base + "blocked/captcha")
        captcha = await driver.detect_blocker()
        await page.goto(base + "@me")
        clean = await driver.detect_blocker()
        return rate, captcha, clean

    rate, captcha, clean = run_on_loop(svc, go())
    assert rate == BlockerKind.RATE_LIMIT and captcha == BlockerKind.CAPTCHA and clean is None


def test_wrong_selectors_are_reported_instead_of_clicking_blindly(stack):
    site, svc, driver = stack
    driver.selectors = {**driver.selectors, "remove_repost_control": ['[data-e2e="does-not-exist"]'], "repost_control": ['[data-e2e="nope"]']}
    svc.open_browser().result(30)
    svc.start_scan().result(60)
    wait_idle(svc)
    svc._settings.action_timeout = 2.0
    svc.start_removal(site.state.ids[:2], confirmed=True).result(60)
    wait_idle(svc)
    assert site.state.removed_calls == []                  # nothing was clicked
    assert svc.counts()["failed"] == 2


def test_closing_the_browser_mid_session_gives_a_clear_error(stack):
    site, svc, _ = stack
    svc.open_browser().result(30)
    svc.close_browser().result(30)
    assert svc.check_login().result(30) is None
    assert any("not open" in r["message"].lower() for r in svc.db.list_activity())


def test_login_detected_by_session_cookie_when_layout_is_unrecognised(stack):
    site, svc, driver = stack
    site.state.hide_nav = True                           # neither login button nor profile link is findable
    svc.open_browser().result(30)
    bm = svc.browser
    assert run_on_loop(svc, bm.has_session()) is True    # cookie name 'sessionid' is present
    assert svc.check_login().result(30) is True


def test_no_cookie_and_unrecognised_layout_is_not_logged_in(stack):
    site, svc, driver = stack
    site.state.logged_in = False
    site.state.hide_nav = True
    svc.open_browser().result(30)
    assert run_on_loop(svc, svc.browser.has_session()) is False
    assert svc.check_login().result(30) is False


def test_username_fallback_from_settings_when_profile_link_missing(stack):
    site, svc, driver = stack
    site.state.hide_nav = True
    svc._settings.tiktok_username = "me"
    svc.open_browser().result(30)
    assert run_on_loop(svc, driver.open_own_profile()) == "me"
    svc.start_scan().result(60)
    wait_idle(svc)
    assert {r.video_id for r in svc.db.list_reposts()} == set(site.state.ids)


def test_missing_username_gives_actionable_message(stack):
    from core.errors import NotLoggedIn

    site, svc, driver = stack
    site.state.hide_nav = True
    svc.open_browser().result(30)
    with pytest.raises(NotLoggedIn) as e:
        run_on_loop(svc, driver.open_own_profile())
    assert "Settings" in str(e.value)


def test_watcher_reports_login_when_cookie_appears(stack, monkeypatch):
    import core.browser_manager as bmod

    monkeypatch.setattr(bmod, "WATCH_INTERVAL", 0.2)
    site, svc, driver = stack
    seen = []
    svc.browser._emitter = svc.emitter                      # the stack fixture builds the manager without one
    svc.emitter.subscribe(lambda e: seen.append(e))
    site.state.logged_in = False
    svc.open_browser().result(30)
    site.state.logged_in = True
    run_on_loop(svc, svc.browser._page.reload())          # user finishes logging in; browser receives the cookie
    end = time.time() + 5
    while time.time() < end and not any(e.data.get("logged_in") is True for e in seen):
        time.sleep(0.1)
    assert any(e.data.get("logged_in") is True for e in seen)
