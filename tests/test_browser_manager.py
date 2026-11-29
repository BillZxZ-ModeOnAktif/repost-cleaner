"""Browser initialisation and session handling using a fake Playwright."""
import os
import stat
import sys

import pytest

from conftest import fast_settings, run
from core.browser_manager import BrowserManager
from core.errors import BrowserLaunchError, BrowserNotReady
from core.events import EventEmitter


class FakePage:
    def __init__(self):
        self.visited = []
        self.url = "about:blank"

    def is_closed(self):
        return False

    async def goto(self, url, **kw):
        self.visited.append(url)
        self.url = url


class FakeContext:
    def __init__(self):
        self.pages = [FakePage()]
        self.handlers = {}
        self.cookies_cleared = 0
        self.closed = False

    def on(self, name, cb):
        self.handlers[name] = cb

    async def new_page(self):
        p = FakePage()
        self.pages.append(p)
        return p

    async def clear_cookies(self):
        self.cookies_cleared += 1

    async def close(self):
        self.closed = True


class FakeChromium:
    def __init__(self, fail=False):
        self.kwargs = None
        self.fail = fail
        self.context = FakeContext()

    async def launch_persistent_context(self, **kwargs):
        if self.fail:
            raise RuntimeError("Chromium distribution 'msedge' is not found\nCall log: ...")
        self.kwargs = kwargs
        return self.context


class FakePW:
    def __init__(self, fail=False):
        self.chromium = FakeChromium(fail)
        self.stopped = False

    async def stop(self):
        self.stopped = True


def make(tmp_path, browser="msedge", fail=False):
    cfg = fast_settings()
    cfg.browser = browser
    pw = FakePW(fail)

    async def starter():
        return pw

    em = EventEmitter()
    events = []
    em.subscribe(events.append)
    bm = BrowserManager(tmp_path / "profile", lambda: cfg, em, playwright_starter=starter)
    return bm, pw, events


def test_start_opens_visible_persistent_browser_on_tiktok(tmp_path):
    bm, pw, events = make(tmp_path, "msedge")
    run(bm.start())
    kw = pw.chromium.kwargs
    assert bm.is_running
    assert kw["headless"] is False                    # the user must see the window to log in
    assert kw["channel"] == "msedge"
    assert kw["user_data_dir"] == str(tmp_path / "profile")
    assert pw.chromium.context.pages[0].visited == ["https://www.tiktok.com/"]
    assert events[-1].data["running"] is True


@pytest.mark.parametrize("browser,channel", [("chrome", "chrome"), ("chromium", None)])
def test_browser_choice_maps_to_channel(tmp_path, browser, channel):
    bm, pw, _ = make(tmp_path, browser)
    run(bm.start())
    assert pw.chromium.kwargs.get("channel") == channel


def test_start_twice_does_not_open_two_browsers(tmp_path):
    bm, pw, _ = make(tmp_path)

    async def go():
        await bm.start()
        first = pw.chromium.kwargs
        pw.chromium.kwargs = None
        await bm.start()
        return first, pw.chromium.kwargs

    first, second = run(go())
    assert first is not None and second is None


def test_launch_failure_gives_a_friendly_error_and_cleans_up(tmp_path):
    bm, pw, _ = make(tmp_path, fail=True)
    with pytest.raises(BrowserLaunchError) as err:
        run(bm.start())
    assert "choose another browser" in str(err.value).lower()
    assert not bm.is_running and pw.stopped


def test_get_page_requires_running_browser(tmp_path):
    bm, _, _ = make(tmp_path)
    with pytest.raises(BrowserNotReady):
        run(bm.get_page())


def test_user_closing_the_window_is_detected(tmp_path):
    bm, pw, events = make(tmp_path)
    run(bm.start())
    pw.chromium.context.handlers["close"]()
    assert not bm.is_running
    assert events[-1].data["running"] is False


def test_logout_clears_cookies_only(tmp_path):
    bm, pw, _ = make(tmp_path)

    async def go():
        await bm.start()
        await bm.logout_local()

    run(go())
    assert pw.chromium.context.cookies_cleared == 1 and bm.is_running
    assert (tmp_path / "profile").exists()


def test_clear_local_session_deletes_profile_and_closes_browser(tmp_path):
    bm, pw, _ = make(tmp_path)

    async def go():
        await bm.start()
        (tmp_path / "profile" / "Cookies").write_text("secret")
        await bm.clear_local_session()

    run(go())
    assert not bm.is_running and pw.chromium.context.closed
    assert not (tmp_path / "profile" / "Cookies").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_profile_dir_is_private_to_the_user(tmp_path):
    bm, _, _ = make(tmp_path)
    run(bm.start())
    mode = stat.S_IMODE(os.stat(tmp_path / "profile").st_mode)
    assert mode & 0o077 == 0
