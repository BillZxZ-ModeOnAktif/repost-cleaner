"""Settings page: browser, theme, scan/processing preferences, session & data."""
from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLineEdit,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from config.settings import MIN_PROCESS_DELAY, MIN_SCAN_DELAY, THEME_CHOICES, Settings, available_browsers
from gui.bridge import AppBridge
from gui.widgets import PageHeader, make_button, make_label


def _dspin(lo: float, hi: float, step: float = 0.5, suffix: str = " s") -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setSingleStep(step)
    s.setDecimals(1)
    s.setSuffix(suffix)
    s.setFixedWidth(120)
    return s


def _ispin(lo: int, hi: int) -> QSpinBox:
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setFixedWidth(120)
    return s


def _form(group: QGroupBox) -> QFormLayout:
    f = QFormLayout(group)
    f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
    f.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
    f.setHorizontalSpacing(24)
    f.setVerticalSpacing(10)
    return f


def _row(f: QFormLayout, text: str, widget: QWidget) -> None:
    label = make_label(text)
    label.setMinimumWidth(280)
    f.addRow(label, widget)


class SettingsPage(QWidget):
    theme_changed = Signal(str)

    def __init__(self, bridge: AppBridge, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.bridge = bridge
        self.service = bridge.service

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        outer.addWidget(scroll)
        body = QWidget()
        body.setObjectName("Content")
        scroll.setWidget(body)
        root = QVBoxLayout(body)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addWidget(PageHeader("Settings", "Delays have safety minimums that cannot be lowered."))

        # ---- general
        g = QGroupBox("Browser and appearance")
        f = _form(g)
        self.browser = QComboBox()
        self.browser.setMinimumWidth(260)
        for key, label in available_browsers().items():
            self.browser.addItem(label, key)
        self.theme = QComboBox()
        self.theme.setMinimumWidth(260)
        for key, label in THEME_CHOICES.items():
            self.theme.addItem(label, key)
        _row(f, "Browser", self.browser)
        _row(f, "", make_label("Changing the browser takes effect the next time you open it.", "small"))
        _row(f, "Theme", self.theme)
        self.username = QLineEdit()
        self.username.setMinimumWidth(260)
        self.username.setPlaceholderText("optional, e.g. myname (without @)")
        _row(f, "TikTok username", self.username)
        _row(f, "", make_label("Only used if the app cannot read your profile link from the page. Not a password.", "small"))
        self.auto_update = QCheckBox("Check for updates when the app starts")
        _row(f, "Updates", self.auto_update)
        root.addWidget(g)

        # ---- scan
        g = QGroupBox("Scan settings")
        f = _form(g)
        self.scan_min = _dspin(MIN_SCAN_DELAY, 30)
        self.scan_max = _dspin(MIN_SCAN_DELAY, 60)
        self.idle_rounds = _ispin(2, 20)
        self.max_items = _ispin(1, 100000)
        _row(f, "Pause between scrolls (min)", self.scan_min)
        _row(f, "Pause between scrolls (max)", self.scan_max)
        _row(f, "Stop after N scrolls without new items", self.idle_rounds)
        _row(f, "Maximum items per scan", self.max_items)
        root.addWidget(g)

        # ---- processing
        g = QGroupBox("Processing preferences")
        f = _form(g)
        self.proc_min = _dspin(MIN_PROCESS_DELAY, 120)
        self.proc_max = _dspin(MIN_PROCESS_DELAY, 300)
        self.max_fail = _ispin(1, 20)
        self.timeout = _dspin(2, 60)
        self.post_click = _dspin(0.5, 20)
        _row(f, "Pause between items (min)", self.proc_min)
        _row(f, "Pause between items (max)", self.proc_max)
        _row(f, "Stop after N failures in a row", self.max_fail)
        _row(f, "Wait for page elements up to", self.timeout)
        _row(f, "Wait after clicking Remove", self.post_click)
        root.addWidget(g)

        save_row = QHBoxLayout()
        self.save_btn = make_button("Save Settings", "primary")
        self.saved_label = make_label("", "small")
        save_row.addWidget(self.save_btn)
        save_row.addWidget(self.saved_label)
        save_row.addStretch(1)
        root.addLayout(save_row)

        # ---- session
        g = QGroupBox("Local session")
        v = QVBoxLayout(g)
        v.addWidget(
            make_label(
                "Your TikTok login lives only inside the browser profile on this computer. The app never stores your password "
                "and never uploads cookies anywhere.",
                "muted",
                wrap=True,
            )
        )
        row = QHBoxLayout()
        self.logout_btn = make_button("Logout (clear browser cookies)")
        self.clear_session_btn = make_button("Clear Local Session", "danger", "Closes the browser and deletes its whole profile folder")
        row.addWidget(self.logout_btn)
        row.addWidget(self.clear_session_btn)
        row.addStretch(1)
        v.addLayout(row)
        root.addWidget(g)

        # ---- data
        g = QGroupBox("Data and maintenance")
        v = QVBoxLayout(g)
        row = QHBoxLayout()
        self.export_btn = make_button("Export Activity Report (CSV)…")
        self.clear_hist_btn = make_button("Clear History", "danger")
        self.selectors_btn = make_button("Create Selector Override File", tooltip="Editable selectors.json for when TikTok changes its layout")
        row.addWidget(self.export_btn)
        row.addWidget(self.clear_hist_btn)
        row.addWidget(self.selectors_btn)
        row.addStretch(1)
        v.addLayout(row)
        self.data_label = make_label("", "small", wrap=True)
        v.addWidget(self.data_label)
        root.addWidget(g)
        root.addStretch(1)

        self.save_btn.clicked.connect(self.save)
        self.logout_btn.clicked.connect(lambda: self._confirm("Log out locally?", "Browser cookies will be deleted.", self.service.logout))
        self.clear_session_btn.clicked.connect(
            lambda: self._confirm("Clear local session?", "The browser will close and its profile (including your login) will be deleted.", self.service.clear_local_session)
        )
        self.export_btn.clicked.connect(self.export_csv)
        self.clear_hist_btn.clicked.connect(
            lambda: self._confirm("Clear history?", "The whole activity history will be deleted.", self.clear_history)
        )
        self.selectors_btn.clicked.connect(self.create_selectors)
        self.load()

    # ----------------------------------------------------------------- state
    def load(self) -> None:
        s = self.service.settings
        self.browser.setCurrentIndex(max(0, self.browser.findData(s.browser)))
        self.theme.setCurrentIndex(max(0, self.theme.findData(s.theme)))
        self.username.setText(s.tiktok_username)
        self.auto_update.setChecked(s.auto_check_updates)
        self.scan_min.setValue(s.scan_delay_min)
        self.scan_max.setValue(s.scan_delay_max)
        self.idle_rounds.setValue(s.scan_max_idle_rounds)
        self.max_items.setValue(s.scan_max_items)
        self.proc_min.setValue(s.process_delay_min)
        self.proc_max.setValue(s.process_delay_max)
        self.max_fail.setValue(s.max_consecutive_failures)
        self.timeout.setValue(s.action_timeout)
        self.post_click.setValue(s.post_click_wait)

    def save(self) -> None:
        new = Settings(
            browser=self.browser.currentData(),
            theme=self.theme.currentData(),
            tiktok_username=self.username.text(),
            auto_check_updates=self.auto_update.isChecked(),
            scan_delay_min=self.scan_min.value(),
            scan_delay_max=self.scan_max.value(),
            scan_max_idle_rounds=self.idle_rounds.value(),
            scan_max_items=self.max_items.value(),
            process_delay_min=self.proc_min.value(),
            process_delay_max=self.proc_max.value(),
            max_consecutive_failures=self.max_fail.value(),
            action_timeout=self.timeout.value(),
            post_click_wait=self.post_click.value(),
        )
        old_theme = self.service.settings.theme
        saved = self.service.update_settings(new)
        self.load()  # show the normalised values actually in force
        self.saved_label.setText("Saved.")
        if saved.theme != old_theme:
            self.theme_changed.emit(saved.theme)

    # --------------------------------------------------------------- actions
    def _confirm(self, title: str, text: str, action: Callable[[], object]) -> None:
        answer = QMessageBox.question(
            self, title, text, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No
        )
        if answer == QMessageBox.StandardButton.Yes:
            action()

    def clear_history(self) -> None:
        self.service.db.clear_activity()
        self.data_label.setText("History cleared.")

    def export_csv(self) -> None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path, _ = QFileDialog.getSaveFileName(self, "Export activity report", f"repost_cleaner_activity_{stamp}.csv", "CSV files (*.csv)")
        if path:
            n = self.service.db.export_activity_csv(path)
            self.data_label.setText(f"Exported {n} rows to {path}")

    def create_selectors(self) -> None:
        path = self.service.create_selector_template()
        self.data_label.setText(f"Selector file: {path}\nEdit it, then restart the app. Delete it to return to the defaults.")
