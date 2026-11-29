"""Dashboard: counters, progress, browser status, controls and the activity log."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QProgressBar, QVBoxLayout, QWidget

from core.task_controller import TaskState
from gui.bridge import AppBridge
from gui.widgets import Card, ControlBar, LogView, PageHeader, StatCard, StatusPill, make_button, make_label

_STATE_TONE = {
    "idle": ("Idle", "idle"),
    "running": ("Running", "busy"),
    "paused": ("Paused", "warn"),
    "blocked": ("Waiting for you", "warn"),
    "stopping": ("Stopping…", "warn"),
    "stopped": ("Stopped", "idle"),
    "finished": ("Finished", "ok"),
}


class DashboardPage(QWidget):
    start_requested = Signal()
    retry_requested = Signal()

    def __init__(self, bridge: AppBridge, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.bridge = bridge
        self.service = bridge.service
        self._state = TaskState.IDLE.value

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)
        root.addWidget(PageHeader("Dashboard", "Overview of your repost clean-up. Nothing changes on TikTok until you confirm a removal."))

        grid = QGridLayout()
        grid.setSpacing(14)
        self.card_total = StatCard("Reposts found", "#6d8dff", "Collected by the last scan")
        self.card_done = StatCard("Removed", "#3ecf8e", "Verified from the page")
        self.card_failed = StatCard("Failed", "#ff5d6c", "Safe to retry")
        self.card_pending = StatCard("Not processed yet", "#f5a524", "Waiting for your choice")
        for i, card in enumerate((self.card_total, self.card_done, self.card_failed, self.card_pending)):
            grid.addWidget(card, 0, i)
            grid.setColumnStretch(i, 1)
        root.addLayout(grid)

        mid = QHBoxLayout()
        mid.setSpacing(14)
        progress_card = Card()
        progress_card.layout_.addWidget(make_label("Progress", "section"))
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress_anim = QPropertyAnimation(self.progress, b"value", self)
        self.progress_anim.setDuration(250)
        self.progress_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.progress_label = make_label("No reposts scanned yet.", "muted")
        self.run_label = make_label("", "small")
        self.state_pill = StatusPill("Idle", "idle")
        row = QHBoxLayout()
        row.addWidget(self.progress_label, 1)
        row.addWidget(self.state_pill)
        progress_card.layout_.addWidget(self.progress)
        progress_card.layout_.addLayout(row)
        progress_card.layout_.addWidget(self.run_label)
        self.controls = ControlBar("Start")
        progress_card.layout_.addWidget(self.controls)
        mid.addWidget(progress_card, 3)

        browser_card = Card()
        browser_card.layout_.addWidget(make_label("Browser & connection", "section"))
        pills = QHBoxLayout()
        self.browser_pill = StatusPill("Browser closed", "idle")
        self.login_pill = StatusPill("Login unknown", "idle")
        pills.addWidget(self.browser_pill)
        pills.addWidget(self.login_pill)
        pills.addStretch(1)
        browser_card.layout_.addLayout(pills)
        self.browser_msg = make_label("Open the browser, then log in to TikTok yourself.", "small", wrap=True)
        browser_card.layout_.addWidget(self.browser_msg)
        btns = QHBoxLayout()
        self.open_btn = make_button("Open Browser", "primary")
        self.check_btn = make_button("Check Login")
        self.close_btn = make_button("Close Browser", "ghost")
        for b in (self.open_btn, self.check_btn, self.close_btn):
            btns.addWidget(b)
        btns.addStretch(1)
        browser_card.layout_.addLayout(btns)
        mid.addWidget(browser_card, 2)
        root.addLayout(mid)

        root.addWidget(make_label("Activity log", "section"))
        self.log_view = LogView()
        root.addWidget(self.log_view, 1)
        for row in reversed(self.service.db.list_activity(limit=60)):  # show recent history right away
            self.log_view.append_entry(row["ts"], row["level"], row["action"], row["message"])

        # ---- wiring
        self.open_btn.clicked.connect(self.service.open_browser)
        self.check_btn.clicked.connect(self.service.check_login)
        self.close_btn.clicked.connect(self.service.close_browser)
        self.controls.start_clicked.connect(self.start_requested)
        self.controls.retry_clicked.connect(self.retry_requested)
        self.controls.pause_clicked.connect(self.service.pause)
        self.controls.resume_clicked.connect(self.service.resume)
        self.controls.stop_clicked.connect(self.service.stop)
        bridge.log.connect(lambda ts, lvl, act, vid, msg: self.log_view.append_entry(ts, lvl, act, msg))
        bridge.state_changed.connect(lambda state, task: self.set_state(state))
        bridge.data_changed.connect(self.refresh)
        bridge.browser_status.connect(self.on_browser_status)
        bridge.removal_progress.connect(self.on_removal_progress)
        self.refresh()

    # ------------------------------------------------------------------ data
    def refresh(self) -> None:
        c = self.service.counts()
        total = c["total"]
        self.card_total.set_value(total)
        self.card_done.set_value(c["removed"])
        self.card_failed.set_value(c["failed"])
        self.card_failed.set_caption(
            f"Safe to retry. + {c['uncertain']} need a manual check" if c["uncertain"] else "Safe to retry"
        )
        self.card_pending.set_value(c["pending"])
        pct = int(round(100 * c["removed"] / total)) if total else 0
        self.progress_anim.stop()
        self.progress_anim.setStartValue(self.progress.value())
        self.progress_anim.setEndValue(pct)
        self.progress_anim.start()
        self.progress_label.setText(f"{c['removed']} of {total} removed ({pct}%)" if total else "No reposts scanned yet.")
        self._update_controls()

    def _update_controls(self) -> None:
        c = self.service.counts()
        self.controls.set_state(self._state, has_pending=c["pending"] + c["failed"] > 0, has_failed=c["failed"] > 0)

    def set_state(self, state: str) -> None:
        self._state = state
        text, tone = _STATE_TONE.get(state, (state, "idle"))
        self.state_pill.set_status(text, tone)
        self._update_controls()

    def on_removal_progress(self, done: int, total: int, removed: int, failed: int, uncertain: int) -> None:
        self.run_label.setText(f"Current run: {done}/{total} processed · {removed} removed · {failed} failed · {uncertain} need a manual check")

    def on_browser_status(self, status: dict) -> None:
        if "running" in status:
            running = bool(status["running"])
            self.browser_pill.set_status("Browser open" if running else "Browser closed", "ok" if running else "idle")
            if not running:
                self.login_pill.set_status("Login unknown", "idle")
        logged_in = status.get("logged_in", "keep")
        if logged_in is True:
            self.login_pill.set_status("Logged in", "ok")
        elif logged_in is False:
            self.login_pill.set_status("Not logged in", "warn")
        elif logged_in is None and "logged_in" in status:
            self.login_pill.set_status("Login unknown", "idle")
        if status.get("message"):
            self.browser_msg.setText(status["message"])
