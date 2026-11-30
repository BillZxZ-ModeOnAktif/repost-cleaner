"""'Scan Reposts' page: guided steps, read-only scan, capability check."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication, QHBoxLayout, QProgressBar, QVBoxLayout, QWidget

from core import browser_script
from core.models import ScanResult
from gui.bridge import AppBridge
from gui.widgets import Card, PageHeader, make_button, make_label


class ScanPage(QWidget):
    open_manager_requested = Signal()

    def __init__(self, bridge: AppBridge, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.bridge = bridge
        self.service = bridge.service

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)
        root.addWidget(PageHeader("Scan Reposts", "Reads your own Reposts tab on TikTok Web. A scan is read-only: it never changes anything."))

        quick = Card()
        quick.layout_.addWidget(make_label("Quick mode: use your normal browser (recommended if login fails here)", "section"))
        quick.layout_.addWidget(
            make_label(
                "TikTok can block login inside the app's own browser window. This mode runs in <b>your default browser</b>, "
                "where you are already logged in. The app never touches that browser's cookies.<br>"
                "1. Click <b>Open TikTok in my browser</b>, open your <b>profile → Reposts</b> tab.<br>"
                "2. Click <b>Copy script</b>.<br>"
                "3. Press <b>F12</b> → <b>Console</b>. If Chrome asks, type <b>allow pasting</b> and Enter. Paste (Ctrl+V), Enter.<br>"
                "4. A small panel appears at the bottom right: press <b>Start</b>. It verifies every removal and stops by itself on a captcha or limit.",
                "muted",
                wrap=True,
            )
        )
        qrow = QHBoxLayout()
        self.quick_open_btn = make_button("Open TikTok in my browser", "primary")
        self.quick_copy_btn = make_button("Copy script", "primary")
        self.quick_msg = make_label("", "small")
        qrow.addWidget(self.quick_open_btn)
        qrow.addWidget(self.quick_copy_btn)
        qrow.addWidget(self.quick_msg, 1)
        quick.layout_.addLayout(qrow)
        root.addWidget(quick)
        self.quick_open_btn.clicked.connect(self._quick_open)
        self.quick_copy_btn.clicked.connect(self._quick_copy)

        steps = Card()
        steps.layout_.addWidget(make_label("How it works (app browser mode)", "section"))
        steps.layout_.addWidget(
            make_label(
                "1. Click <b>Open Browser</b> and log in to TikTok yourself in that window (the app never sees your password).<br>"
                "2. Click <b>Check Login</b>.<br>"
                "3. Optional but recommended: <b>Capability Check</b> confirms the Reposts tab and the Remove control exist - without removing anything.<br>"
                "4. Click <b>Start Scan</b>, then review the result in <b>Repost Manager</b>.",
                "muted",
                wrap=True,
            )
        )
        row = QHBoxLayout()
        self.open_btn = make_button("Open Browser", "primary")
        self.login_btn = make_button("Check Login")
        self.cap_btn = make_button("Capability Check", tooltip="Read-only dry run of every step except the actual removal click")
        self.scan_btn = make_button("Start Scan", "primary")
        self.stop_btn = make_button("Stop", "danger")
        for b in (self.open_btn, self.login_btn, self.cap_btn, self.scan_btn, self.stop_btn):
            row.addWidget(b)
        row.addStretch(1)
        steps.layout_.addLayout(row)
        root.addWidget(steps)

        result = Card()
        result.layout_.addWidget(make_label("Scan status", "section"))
        self.busy = QProgressBar()
        self.busy.setRange(0, 1)
        self.busy.setValue(0)
        self.busy.setTextVisible(False)
        self.status_label = make_label("No scan has run in this session.", "muted", wrap=True)
        self.counts_label = make_label("", "small")
        result.layout_.addWidget(self.busy)
        result.layout_.addWidget(self.status_label)
        result.layout_.addWidget(self.counts_label)
        self.go_btn = make_button("Open Repost Manager")
        self.go_btn.setVisible(False)
        result.layout_.addWidget(self.go_btn)
        root.addWidget(result)

        self.report_card = Card()
        self.report_card.layout_.addWidget(make_label("Capability check", "section"))
        self.report_label = make_label("Not run yet.", "muted", wrap=True)
        self.report_card.layout_.addWidget(self.report_label)
        root.addWidget(self.report_card)
        root.addStretch(1)

        self.open_btn.clicked.connect(self.service.open_browser)
        self.login_btn.clicked.connect(self.service.check_login)
        self.cap_btn.clicked.connect(self._start_check)
        self.scan_btn.clicked.connect(self._start_scan)
        self.stop_btn.clicked.connect(self.service.stop)
        self.go_btn.clicked.connect(self.open_manager_requested)
        bridge.scan_progress.connect(self.on_progress)
        bridge.capability_report.connect(self.on_report)
        bridge.task_finished.connect(self.on_finished)
        bridge.state_changed.connect(lambda s, t: self._set_busy(s))
        self._set_busy("idle")

    def _quick_open(self) -> None:
        ok = browser_script.open_in_default_browser()
        self.quick_msg.setText("Opened in your default browser." if ok else "Could not open the browser. Open tiktok.com yourself.")

    def _quick_copy(self) -> None:
        try:
            text = browser_script.load_script()
        except OSError as exc:
            self.quick_msg.setText(f"Script file not found: {exc}")
            return
        QApplication.clipboard().setText(text)
        self.quick_msg.setText("Script copied. Paste it into the browser Console (F12).")

    def _start_scan(self) -> None:
        self.status_label.setText("Scanning…")
        self.go_btn.setVisible(False)
        self.service.start_scan()

    def _start_check(self) -> None:
        self.report_label.setText("Checking…")
        self.service.start_capability_check()

    def _set_busy(self, state: str) -> None:
        active = state in ("running", "paused", "blocked", "stopping")
        self.busy.setRange(0, 0 if active else 1)
        self.scan_btn.setEnabled(not active)
        self.cap_btn.setEnabled(not active)
        self.stop_btn.setEnabled(active)

    def on_progress(self, seen: int, new: int, message: str) -> None:
        self.counts_label.setText(f"{seen} reposts seen · {new} new to the local database")

    def on_report(self, ok: bool, notes: list) -> None:
        head = "<b>All checks passed.</b>" if ok else "<b>Not everything could be confirmed:</b>"
        self.report_label.setText(head + "<br>" + "<br>".join(f"• {n}" for n in notes))

    def on_finished(self, task: str, result: object, error: object, state: str) -> None:
        if task != "scan":
            return
        if error:
            self.status_label.setText(f"Scan stopped: {error}")
        elif state == "stopped":
            self.status_label.setText("Scan stopped by you. Items found so far were kept.")
        elif isinstance(result, ScanResult):
            if not result.tab_available:
                self.status_label.setText(result.reason + " Try the Capability Check, or check your profile manually in the browser.")
            else:
                self.status_label.setText(f"Scan finished: {result.seen} reposts ({result.new_items} new). {result.reason}")
                self.go_btn.setVisible(result.seen > 0)
