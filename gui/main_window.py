"""Main window: sidebar navigation + pages + global banners."""
from __future__ import annotations

from typing import List, Optional

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from config.settings import APP_NAME, APP_VERSION
from core.app_service import AppService
from gui.about import AboutPage
from gui.bridge import AppBridge
from gui.dashboard import DashboardPage
from gui.history import HistoryPage
from gui.repost_manager import ConfirmRemovalDialog, RepostManagerPage
from gui.scanner import ScanPage
from gui.settings import SettingsPage
from core import updater
from gui.theme import apply_theme
from gui.updates import UpdateController
from gui.widgets import FadeStack, make_button, make_label

NAV = ["Dashboard", "Scan Reposts", "Repost Manager", "Activity History", "Settings", "About"]


class MainWindow(QWidget):
    def __init__(self, service: AppService):
        super().__init__()
        self.service = service
        self.bridge = AppBridge(service, self)
        self.setWindowTitle(f"{APP_NAME}")
        self.resize(1180, 760)
        self.setMinimumSize(980, 640)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- sidebar
        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(220)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 22, 14, 16)
        sl.setSpacing(4)
        brand = make_label(APP_NAME)
        brand.setObjectName("Brand")
        sl.addWidget(brand)
        sl.addWidget(make_label("Repost management for your account", "small", wrap=True))
        sl.addSpacing(18)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: List[QPushButton] = []
        for i, name in enumerate(NAV):
            b = QPushButton(name)
            b.setObjectName("NavButton")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.nav_group.addButton(b, i)
            self.nav_buttons.append(b)
            sl.addWidget(b)
        sl.addStretch(1)
        sl.addWidget(make_label(f"v{APP_VERSION}", "small"))
        root.addWidget(side)

        # ---- content
        content = QWidget()
        content.setObjectName("Content")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)

        self.banner = QFrame()
        self.banner.setObjectName("Banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(16, 10, 16, 10)
        self.banner_label = make_label("", wrap=True)
        self.banner_btn = make_button("Resume")
        self.banner_dismiss = make_button("Dismiss")
        bl.addWidget(self.banner_label, 1)
        bl.addWidget(self.banner_btn)
        bl.addWidget(self.banner_dismiss)
        self.banner.setVisible(False)
        wrap = QVBoxLayout()
        wrap.setContentsMargins(28, 14, 28, 0)
        wrap.addWidget(self.banner)
        cl.addLayout(wrap)

        self.update_banner = QFrame()
        self.update_banner.setObjectName("Banner")
        ul = QHBoxLayout(self.update_banner)
        ul.setContentsMargins(16, 10, 16, 10)
        self.update_label = make_label("", wrap=True)
        self.update_btn = make_button("Update now", "primary")
        self.update_later = make_button("Later")
        ul.addWidget(self.update_label, 1)
        ul.addWidget(self.update_btn)
        ul.addWidget(self.update_later)
        self.update_banner.setVisible(False)
        uwrap = QVBoxLayout()
        uwrap.setContentsMargins(28, 14, 28, 0)
        uwrap.addWidget(self.update_banner)
        cl.addLayout(uwrap)
        self._update_info = None

        self.stack = FadeStack()
        self.dashboard = DashboardPage(self.bridge)
        self.scan_page = ScanPage(self.bridge)
        self.manager = RepostManagerPage(self.bridge)
        self.history = HistoryPage(self.bridge)
        self.settings_page = SettingsPage(self.bridge)
        self.about = AboutPage()
        for page in (self.dashboard, self.scan_page, self.manager, self.history, self.settings_page, self.about):
            self.stack.addWidget(page)
        cl.addWidget(self.stack, 1)
        root.addWidget(content, 1)

        # ---- wiring
        self.nav_group.idClicked.connect(self.stack.set_page)
        self.nav_buttons[0].setChecked(True)
        self.dashboard.start_requested.connect(self._start_from_dashboard)
        self.dashboard.retry_requested.connect(self.retry_flow)
        self.manager.start_requested.connect(self.start_removal_flow)
        self.manager.retry_requested.connect(self.retry_flow)
        self.scan_page.open_manager_requested.connect(lambda: self.go_to("Repost Manager"))
        self.settings_page.theme_changed.connect(self._apply_theme)
        self.bridge.blocked.connect(self._on_blocked)
        self.bridge.unblocked.connect(self._hide_banner)
        self.bridge.selector_failure.connect(self._on_selector_failure)
        self.bridge.task_finished.connect(self._on_task_finished)
        self.banner_btn.clicked.connect(self._banner_action)
        self.banner_dismiss.clicked.connect(self._hide_banner)
        self._banner_mode = ""

        # ---- updates (anonymous GET to GitHub Releases; installs only after the user clicks)
        self.updates = UpdateController(self.service.paths.root, parent=self)
        self.updates.available.connect(self._on_update_available)
        self.updates.up_to_date.connect(lambda: self._update_msg("You are on the latest version.", False))
        self.updates.failed.connect(lambda m: self._update_msg(m, False))
        self.updates.progress.connect(self._on_update_progress)
        self.updates.ready.connect(self._on_update_ready)
        self.update_btn.clicked.connect(self._start_update)
        self.update_later.clicked.connect(lambda: self.update_banner.setVisible(False))
        self.about.check_requested.connect(self._manual_update_check)
        self._manual_check = False
        if self.service.settings.auto_check_updates:
            QTimer.singleShot(3000, self.updates.check)

    # --------------------------------------------------------------- updates
    def _manual_update_check(self) -> None:
        self._manual_check = True
        self.about.set_update_status("Checking…")
        self.updates.check()

    def _update_msg(self, text: str, show_banner: bool) -> None:
        if self._manual_check:
            self.about.set_update_status(text)
        self._manual_check = False

    def _on_update_available(self, info) -> None:
        self._update_info = info
        self._manual_check = False
        self.about.set_update_status(f"Version {info.version} is available.")
        self.update_label.setText(f"<b>Version {info.version} is available.</b> The installer is verified before it is run.")
        self.update_btn.setEnabled(True)
        self.update_banner.setVisible(True)

    def _start_update(self) -> None:
        if self.service.controller.is_active:
            QMessageBox.information(self, "Task running", "Finish or stop the running task first, then update.")
            return
        self.update_btn.setEnabled(False)
        self.update_label.setText("Downloading update… 0%")
        self.updates.download(self._update_info)

    def _on_update_progress(self, done: int, total: int) -> None:
        pct = int(done * 100 / total) if total else 0
        self.update_label.setText(f"Downloading update… {pct}%")

    def _on_update_ready(self, path) -> None:
        if sys.platform != "win32":
            self.update_label.setText(f"Update downloaded and verified: {path}. Run it to install.")
            return
        self.update_label.setText("Installing… the app will restart.")
        try:
            updater.launch_installer(Path(path), Path(sys.executable) if getattr(sys, "frozen", False) else None)
        except Exception as exc:
            self.update_label.setText(f"Could not start the installer: {exc}")
            self.update_btn.setEnabled(True)
            return
        self.close()

    # ------------------------------------------------------------ navigation
    def go_to(self, name: str) -> None:
        idx = NAV.index(name)
        self.nav_buttons[idx].setChecked(True)
        self.stack.set_page(idx)

    def _apply_theme(self, theme: str) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, theme)

    # --------------------------------------------------------------- removal
    def _start_from_dashboard(self) -> None:
        ids = self.manager.selected_ids()
        if ids:
            self.start_removal_flow(ids)
        else:
            self.go_to("Repost Manager")
            self.manager.selected_label.setText("Choose the reposts you want to remove, then press 'Remove Selected…'.")

    def start_removal_flow(self, ids: List[str]) -> bool:
        """Ask for confirmation, then start. Returns True if removal was started."""
        if not ids:
            return False
        dlg = ConfirmRemovalDialog(len(ids), parent=self)
        if dlg.exec() != ConfirmRemovalDialog.DialogCode.Accepted:
            self.service.log.info("remove", "Removal cancelled before starting.")
            return False
        return self.service.start_removal(ids, confirmed=True) is not None

    def retry_flow(self) -> bool:
        ids = self.service.failed_ids()
        if not ids:
            return False
        dlg = ConfirmRemovalDialog(len(ids), retry=True, parent=self)
        if dlg.exec() != ConfirmRemovalDialog.DialogCode.Accepted:
            return False
        return self.service.retry_failed(confirmed=True) is not None

    # --------------------------------------------------------------- banners
    def _show_banner(self, text: str, mode: str, button: str) -> None:
        self._banner_mode = mode
        self.banner_label.setText(text)
        self.banner_btn.setText(button)
        self.banner_btn.setVisible(bool(button))
        self.banner.setVisible(True)

    def _hide_banner(self) -> None:
        self.banner.setVisible(False)
        self._banner_mode = ""

    def _banner_action(self) -> None:
        if self._banner_mode == "blocked":
            self.service.resume()
        self._hide_banner()

    def _on_blocked(self, kind: str, message: str) -> None:
        self._show_banner(
            f"{message} Automation is paused. Handle it yourself in the browser window, then press Resume. The app will not try to bypass it.",
            "blocked",
            "I've handled it - Resume",
        )

    def _on_selector_failure(self, message: str) -> None:
        self._show_banner(
            f"Possible TikTok layout change: {message} Please check the page manually (see Settings → selector override).", "selector", ""
        )

    def _on_task_finished(self, task: str, result: object, error: object, state: str) -> None:
        if task == "remove" and result is not None and getattr(result, "uncertain", 0):
            self._show_banner(
                f"{result.uncertain} item(s) could not be verified and are marked 'Needs manual check'. They will not be retried automatically - "
                "check your profile, then run a new scan to update their status.",
                "uncertain",
                "",
            )

    # ----------------------------------------------------------------- close
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.service.controller.is_active:
            answer = QMessageBox.question(
                self, "Task running", "A task is still running. Stop it and quit?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self.bridge.close()
        self.service.shutdown()
        event.accept()
