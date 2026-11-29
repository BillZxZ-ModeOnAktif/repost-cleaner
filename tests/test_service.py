"""AppService: end-to-end wiring with mocks, and error handling."""
import json
import time

import pytest

from config.settings import get_paths
from conftest import fast_settings
from core.app_service import AppService
from core.events import EventKind
from core.models import BlockerKind, RepostStatus
from core.task_controller import TaskState
from mocks import MockBrowser, MockDriver, vid


def wait_for(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def svc_factory(tmp_path):
    made = []

    def build(driver=None, browser=None):
        s = AppService(get_paths(tmp_path / f"d{len(made)}"), browser=browser or MockBrowser(), driver=driver or MockDriver(count=5, page_size=5))
        s._settings = fast_settings()
        s.events = []
        s.emitter.subscribe(s.events.append)
        made.append(s)
        return s

    yield build
    for s in made:
        s.shutdown()


def idle(s):
    return not s.controller.is_active


def test_scan_then_remove_end_to_end(svc_factory):
    s = svc_factory()
    s.start_scan().result(5)
    assert s.counts()["total"] == 5 and wait_for(lambda: idle(s))
    s.start_removal(s.pending_ids(), confirmed=True).result(5)
    assert wait_for(lambda: idle(s))
    assert s.counts()["removed"] == 5
    done = [e for e in s.events if e.kind == EventKind.TASK_FINISHED]
    assert [d.data["task"] for d in done] == ["scan", "remove"]


def test_removal_without_confirmation_is_refused(svc_factory):
    s = svc_factory()
    s.start_scan().result(5)
    assert s.start_removal(s.pending_ids(), confirmed=False) is None
    assert s.driver.clicks() == [] and s.counts()["removed"] == 0


def test_second_task_while_busy_is_rejected(svc_factory):
    d = MockDriver(count=5, page_size=5)
    d.open_delay = 0.05
    s = svc_factory(driver=d)
    s.start_scan().result(5)
    wait_for(lambda: idle(s))
    f = s.start_removal(s.pending_ids(), confirmed=True)
    assert wait_for(lambda: s.controller.is_active)
    assert s.start_scan() is None
    s.stop()
    f.result(5)


def test_not_logged_in_is_reported_not_raised(svc_factory):
    s = svc_factory(driver=MockDriver(logged_in=False))
    s.start_scan().result(5)
    fin = [e for e in s.events if e.kind == EventKind.TASK_FINISHED][-1]
    assert "not logged in" in fin.data["error"].lower()
    assert s.controller.state in (TaskState.STOPPED, TaskState.FINISHED)


def test_unexpected_driver_crash_stops_task_cleanly(svc_factory):
    d = MockDriver()

    async def boom():
        raise RuntimeError("kaboom")

    d.visible_items = boom
    s = svc_factory(driver=d)
    s.start_scan().result(5)
    fin = [e for e in s.events if e.kind == EventKind.TASK_FINISHED][-1]
    assert "kaboom" in fin.data["error"]
    assert not s.controller.is_active
    assert s.start_scan() is not None   # service still usable afterwards


def test_check_login_without_open_browser_gives_clear_message(svc_factory):
    s = svc_factory()
    assert s.check_login().result(5) is None
    status = [e for e in s.events if e.kind == EventKind.BROWSER_STATUS][-1]
    assert "not open" in status.data["message"].lower()


def test_open_and_close_browser_and_login_check(svc_factory):
    b = MockBrowser()
    s = svc_factory(browser=b)
    s.open_browser().result(5)
    assert b.running
    assert s.check_login().result(5) is True
    s.close_browser().result(5)
    assert not b.running


def test_logout_and_clear_session_delegate_to_browser(svc_factory):
    b = MockBrowser()
    s = svc_factory(browser=b)
    s.logout().result(5)
    s.clear_local_session().result(5)
    assert b.events == ["logout", "clear"]


def test_settings_persist_across_restart(tmp_path):
    paths = get_paths(tmp_path / "p")
    s = AppService(paths, browser=MockBrowser(), driver=MockDriver())
    new = s.settings
    new.theme = "light"
    new.process_delay_min = 7
    new.process_delay_max = 12
    s.update_settings(new)
    s.shutdown()
    s2 = AppService(paths, browser=MockBrowser(), driver=MockDriver())
    assert s2.settings.theme == "light" and s2.settings.process_delay_min == 7
    s2.shutdown()


def test_broken_selector_override_file_is_ignored_with_warning(tmp_path):
    paths = get_paths(tmp_path / "q")
    paths.selectors_override.write_text("{ not json")
    s = AppService(paths, browser=MockBrowser(), driver=MockDriver())
    msgs = [r["message"] for r in s.db.list_activity()]
    assert any("selectors.json ignored" in m for m in msgs)
    s.shutdown()


def test_selector_override_replaces_defaults_and_rejects_bad_entries(tmp_path):
    from config.selectors import DEFAULT_SELECTORS, load_selectors

    f = tmp_path / "s.json"
    f.write_text(json.dumps({"selectors": {"reposts_tab": ['[data-x="1"]'], "unknown_key": ["a"], "share_button": []}}))
    sel, _, warnings = load_selectors(f)
    assert sel["reposts_tab"] == ['[data-x="1"]']
    assert sel["share_button"] == DEFAULT_SELECTORS["share_button"]
    assert len(warnings) == 2


def test_selector_template_never_overwrites_user_edits(svc_factory):
    s = svc_factory()
    path = s.create_selector_template()
    open(path, "w").write('{"selectors": {"reposts_tab": ["x"]}}')
    s.create_selector_template()
    assert "x" in open(path).read()


def test_pause_resume_stop_through_the_service(svc_factory):
    d = MockDriver(count=6, page_size=6)
    d.open_delay = 0.03
    s = svc_factory(driver=d)
    s.start_scan().result(5)
    wait_for(lambda: idle(s))
    f = s.start_removal(s.pending_ids(), confirmed=True)
    assert wait_for(lambda: s.controller.is_active)
    s.pause()
    assert wait_for(lambda: s.state == TaskState.PAUSED)
    n = len(d.clicks())
    time.sleep(0.3)
    assert len(d.clicks()) <= n + 1   # at most the in-flight item completes
    s.resume()
    assert wait_for(lambda: s.state == TaskState.RUNNING or idle(s))
    s.stop()
    f.result(5)
    assert wait_for(lambda: idle(s))
    assert s.controller.state == TaskState.STOPPED
    left = s.db.list_reposts([RepostStatus.FOUND])
    done = s.db.list_reposts([RepostStatus.REMOVED])
    assert len(done) + len(left) == 6 and len(left) > 0
