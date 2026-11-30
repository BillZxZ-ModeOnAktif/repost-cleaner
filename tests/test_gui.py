"""GUI interaction tests (offscreen Qt, mock browser)."""
import csv
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from config.settings import get_paths
from conftest import fast_settings
from core.app_service import AppService
from core.models import BlockerKind, RepostItem, RepostStatus
from gui.main_window import NAV, MainWindow
from gui.repost_manager import ConfirmRemovalDialog
from gui.theme import apply_theme
from gui.widgets import ControlBar
from mocks import MockBrowser, MockDriver, vid


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    apply_theme(app, "dark")
    return app


@pytest.fixture
def win(qapp, tmp_path):
    svc = AppService(get_paths(tmp_path / "gui"), browser=MockBrowser(), driver=MockDriver(count=6, page_size=6))
    svc._settings = fast_settings()
    w = MainWindow(svc)
    w.show()
    yield w
    w.bridge.close()
    svc.shutdown()
    w.deleteLater()


def pump(ms=50):
    QTest.qWait(ms)


def wait_until(cond, timeout=5000):
    waited = 0
    while waited < timeout:
        if cond():
            return True
        QTest.qWait(25)
        waited += 25
    return False


def scan_and_settle(win):
    """Run a scan and wait until the task is fully finished and the UI knows it."""
    win.service.start_scan().result(5)
    assert wait_until(lambda: win.service.counts()["total"] == 6)
    assert wait_until(lambda: not win.service.controller.is_active and win.manager._state == "finished")
    assert wait_until(lambda: win.manager.model.shown_count() == 6)     # debounced table refresh


def seed(win, n=5):
    items = [RepostItem(video_id=vid(i), url=f"https://www.tiktok.com/@c/video/{vid(i)}", title=f"video {i}", author="c") for i in range(n)]
    win.service.db.add_scanned(items)
    pump(400)


def test_sidebar_has_the_specified_menu_in_order(win):
    assert [b.text() for b in win.nav_buttons] == ["Dashboard", "Scan Reposts", "Repost Manager", "Activity History", "Settings", "About"]
    assert NAV == [b.text() for b in win.nav_buttons]


def test_navigation_switches_pages(win):
    for i, b in enumerate(win.nav_buttons):
        QTest.mouseClick(b, Qt.MouseButton.LeftButton)
        assert win.stack.currentIndex() == i


def test_dashboard_counters_follow_the_database(win):
    seed(win, 5)
    win.service.db.set_status(vid(0), RepostStatus.REMOVED)
    win.service.db.set_status(vid(1), RepostStatus.FAILED, "x")
    pump(450)
    d = win.dashboard
    assert (d.card_total.value_label.text(), d.card_done.value_label.text(), d.card_failed.value_label.text(), d.card_pending.value_label.text()) == ("5", "1", "1", "3")
    assert wait_until(lambda: d.progress.value() == 20)


def test_select_all_clear_and_only_selectable_items(win):
    seed(win, 5)
    win.service.db.set_status(vid(0), RepostStatus.REMOVED)
    win.service.db.set_status(vid(1), RepostStatus.UNCERTAIN, "?")
    pump(450)
    m = win.manager.model
    m.select_all()
    assert sorted(m.checked_ids()) == sorted([vid(2), vid(3), vid(4)])    # removed + uncertain excluded
    m.clear_selection()
    assert m.checked_ids() == []


def test_uncertain_and_removed_rows_have_no_checkbox(win):
    seed(win, 3)
    win.service.db.set_status(vid(0), RepostStatus.UNCERTAIN, "?")
    pump(450)
    m = win.manager.model
    assert not (m.flags(m.index(0, 0)) & Qt.ItemFlag.ItemIsUserCheckable)
    assert m.setData(m.index(0, 0), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole) is False
    assert m.flags(m.index(1, 0)) & Qt.ItemFlag.ItemIsUserCheckable


def test_toggling_a_checkbox_updates_selection_and_label(win):
    seed(win, 3)
    m = win.manager.model
    m.setData(m.index(1, 0), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)
    assert m.checked_ids() == [vid(1)]
    assert win.manager.selected_label.text().startswith("1 selected")
    assert win.manager.controls.start_btn.isEnabled()


def test_search_and_status_filter(win):
    seed(win, 5)
    win.service.db.set_status(vid(2), RepostStatus.FAILED, "x")
    pump(450)
    win.manager.search.setText("video 3")
    assert win.manager.model.shown_count() == 1
    win.manager.search.setText("")
    win.manager.filter.setCurrentIndex(win.manager.filter.findData(RepostStatus.FAILED))
    assert win.manager.model.shown_count() == 1


def test_confirm_dialog_requires_explicit_acknowledgement(qapp):
    dlg = ConfirmRemovalDialog(3)
    assert not dlg.confirm_button.isEnabled()
    dlg.understand.setChecked(True)
    assert dlg.confirm_button.isEnabled()
    dlg.understand.setChecked(False)
    assert not dlg.confirm_button.isEnabled()


def test_cancelling_confirmation_changes_nothing(win, monkeypatch):
    seed(win, 3)
    monkeypatch.setattr(ConfirmRemovalDialog, "exec", lambda self: ConfirmRemovalDialog.DialogCode.Rejected)
    assert win.start_removal_flow([vid(0), vid(1)]) is False
    pump(100)
    assert win.service.driver.clicks() == [] and win.service.counts()["removed"] == 0


def test_full_removal_through_the_gui(win, monkeypatch):
    scan_and_settle(win)
    monkeypatch.setattr(ConfirmRemovalDialog, "exec", lambda self: ConfirmRemovalDialog.DialogCode.Accepted)
    win.manager.model.select_all()
    assert win.manager.controls.start_btn.isEnabled()
    win.manager.controls.start_btn.click()
    assert wait_until(lambda: win.service.counts()["removed"] == 6)
    assert wait_until(lambda: win.dashboard.card_done.value_label.text() == "6")
    assert wait_until(lambda: win.dashboard.state_pill.text() == "Finished")


def test_start_with_nothing_selected_does_not_run(win):
    seed(win, 3)
    win.dashboard.controls.start_btn.setEnabled(True)
    win.dashboard.start_requested.emit()
    assert win.stack.currentIndex() == NAV.index("Repost Manager")
    assert win.service.driver.clicks() == []


@pytest.mark.parametrize(
    "state,enabled",
    [
        ("idle", dict(start=True, pause=False, resume=False, stop=False, retry=True)),
        ("running", dict(start=False, pause=True, resume=False, stop=True, retry=False)),
        ("paused", dict(start=False, pause=False, resume=True, stop=True, retry=False)),
        ("blocked", dict(start=False, pause=False, resume=True, stop=True, retry=False)),
        ("stopping", dict(start=False, pause=False, resume=False, stop=False, retry=False)),
    ],
)
def test_control_bar_enabled_states(qapp, state, enabled):
    bar = ControlBar()
    bar.set_state(state, has_pending=True, has_failed=True)
    got = dict(start=bar.start_btn.isEnabled(), pause=bar.pause_btn.isEnabled(), resume=bar.resume_btn.isEnabled(),
               stop=bar.stop_btn.isEnabled(), retry=bar.retry_btn.isEnabled())
    assert got == enabled


def test_blocker_shows_banner_and_resume_button_continues(win, monkeypatch):
    scan_and_settle(win)
    win.service.driver.blocker_queue = [BlockerKind.CAPTCHA]
    monkeypatch.setattr(ConfirmRemovalDialog, "exec", lambda self: ConfirmRemovalDialog.DialogCode.Accepted)
    win.manager.model.select_all()
    assert win.manager.controls.start_btn.isEnabled()
    win.manager.controls.start_btn.click()
    assert wait_until(lambda: win.banner.isVisible())
    assert "CAPTCHA" in win.banner_label.text() and win.service.driver.clicks() == []
    win.banner_btn.click()
    assert wait_until(lambda: win.service.counts()["removed"] == 6)


def test_retry_failed_button_only_offers_failed_items(win, monkeypatch):
    seed(win, 3)
    win.service.db.set_status(vid(0), RepostStatus.FAILED, "x")
    win.service.db.set_status(vid(1), RepostStatus.UNCERTAIN, "?")
    asked = {}

    def fake_exec(self):
        asked["text"] = self.confirm_button.text()
        return ConfirmRemovalDialog.DialogCode.Rejected

    monkeypatch.setattr(ConfirmRemovalDialog, "exec", fake_exec)
    win.retry_flow()
    assert asked["text"] == "Remove 1"
    assert win.service.failed_ids() == [vid(0)]


def test_settings_page_saves_and_clamps(win):
    sp = win.settings_page
    sp.proc_min.setValue(2.0)
    sp.proc_max.setValue(5.0)
    sp.max_fail.setValue(7)
    sp.theme.setCurrentIndex(sp.theme.findData("light"))
    sp.save()
    s = win.service.settings
    assert (s.process_delay_min, s.process_delay_max, s.max_consecutive_failures, s.theme) == (2.0, 5.0, 7, "light")
    assert win.service.db.get_setting("settings")
    sp.theme.setCurrentIndex(sp.theme.findData("dark"))
    sp.save()


def test_settings_cannot_go_below_safety_minimum(win):
    sp = win.settings_page
    assert sp.proc_min.minimum() >= 2.0 and sp.scan_min.minimum() >= 0.8


def test_history_shows_entries_and_exports_csv(win, tmp_path):
    win.service.log.info("scan", "hello history")
    win.service.log.error("remove", "=SUM(1,1)")
    win.go_to("Activity History")
    pump(500)
    h = win.history
    texts = [h.table.item(r, 4).text() for r in range(h.table.rowCount())]
    assert "hello history" in texts
    out = tmp_path / "report.csv"
    assert h.write_csv(str(out)) >= 2
    rows = list(csv.reader(open(out, encoding="utf-8-sig")))
    assert any(r[4] == "'=SUM(1,1)" for r in rows)
    h.clear_history()
    assert h.table.rowCount() == 0


def test_activity_log_on_dashboard_receives_live_events(win):
    win.service.log.warning("test", "live entry")
    assert wait_until(lambda: "live entry" in win.dashboard.log_view.toPlainText())


def test_browser_buttons_drive_the_browser(win):
    win.dashboard.open_btn.click()
    assert wait_until(lambda: win.service.browser.running)
    assert wait_until(lambda: win.dashboard.browser_pill.text() == "Browser open")
    win.dashboard.check_btn.click()
    assert wait_until(lambda: win.dashboard.login_pill.text() == "Logged in")
    win.dashboard.close_btn.click()
    assert wait_until(lambda: not win.service.browser.running)


def test_scan_page_reports_missing_tab(win):
    win.service.driver.tab_available = False
    win.scan_page.scan_btn.click()
    assert wait_until(lambda: "Reposts tab" in win.scan_page.status_label.text())


def test_capability_report_is_shown(win):
    scan_and_settle(win)
    win.scan_page.cap_btn.click()
    assert wait_until(lambda: "All checks passed" in win.scan_page.report_label.text())


def test_light_theme_applies(qapp):
    apply_theme(qapp, "light")
    assert "#f4f5f9" in qapp.styleSheet()
    apply_theme(qapp, "dark")


def test_quick_mode_copies_script_and_opens_default_browser(win, monkeypatch):
    from core import browser_script

    opened = []
    monkeypatch.setattr(browser_script, "open_in_default_browser", lambda url=browser_script.TIKTOK_URL: opened.append(url) or True)
    page = win.scan_page
    page.quick_copy_btn.click()
    assert "Repost Cleaner" in QApplication.clipboard().text()
    assert "fetch(" not in QApplication.clipboard().text()       # the script makes no network calls
    page.quick_open_btn.click()
    assert opened == [browser_script.TIKTOK_URL]


def test_update_banner_appears_and_manual_check_reports(win):
    from core.updater import UpdateInfo

    win.updates._check = lambda current: UpdateInfo("9.9.9", "https://x", 1, "0" * 64)
    win.about.check_requested.emit()
    end = time.time() + 3
    while time.time() < end and win.update_banner.isHidden():
        pump(50)
    assert not win.update_banner.isHidden()
    assert "9.9.9" in win.update_label.text()
    assert "9.9.9" in win.about.update_status.text()
