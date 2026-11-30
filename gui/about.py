"""'About' page: what the app does and does not do."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from config.settings import APP_NAME, APP_VERSION
from gui.widgets import Card, PageHeader, make_button, make_label

PRINCIPLES = (
    "<b>You stay in control.</b> You log in yourself; the app never asks for or stores your password and never sends cookies anywhere.<br>"
    "<b>Only your own reposts.</b> It uses TikTok's visible <i>Remove repost</i> control on your own profile - no hidden APIs, no database tricks.<br>"
    "<b>Nothing happens without confirmation.</b> One item at a time, with pauses; Pause / Resume / Stop at any moment.<br>"
    "<b>Results are verified.</b> A click is never counted as success; the page must show the change. Unclear results are flagged and never repeated.<br>"
    "<b>It backs off.</b> On CAPTCHA, verification, limits or checkpoints the app stops and waits for you. It never tries to get around them."
)
LIMITS = (
    "TikTok Web does not always show the Reposts tab or the Remove control; availability can depend on your account, region and TikTok's current "
    "rollout. Page selectors are best-effort and may need updating (see Settings → selector override). Use <b>Capability Check</b> first. "
    "Automating a website may be restricted by TikTok's Terms of Service; you use this tool at your own risk."
)


class AboutPage(QWidget):
    check_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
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
        root.addWidget(PageHeader(APP_NAME, f"Version {APP_VERSION} · Local desktop tool for managing your own TikTok reposts"))
        c1 = Card()
        c1.layout_.addWidget(make_label("Principles", "section"))
        c1.layout_.addWidget(make_label(PRINCIPLES, "muted", wrap=True))
        root.addWidget(c1)
        cu = Card()
        cu.layout_.addWidget(make_label("Updates", "section"))
        ur = QHBoxLayout()
        self.update_btn = make_button("Check for updates")
        self.update_status = make_label("Only an anonymous request to GitHub is made; nothing about you is sent.", "muted", wrap=True)
        ur.addWidget(self.update_btn)
        ur.addWidget(self.update_status, 1)
        cu.layout_.addLayout(ur)
        root.addWidget(cu)
        self.update_btn.clicked.connect(self.check_requested)
        c2 = Card()
        c2.layout_.addWidget(make_label("Limitations", "section"))
        c2.layout_.addWidget(make_label(LIMITS, "muted", wrap=True))
        root.addWidget(c2)
        c3 = Card()
        c3.layout_.addWidget(make_label("Local data", "section"))
        c3.layout_.addWidget(
            make_label(
                "Repost list, activity history and settings: SQLite database in your app-data folder. Browser login: Chromium profile in the same folder. "
                "Nothing is uploaded; the only network traffic is the browser talking to TikTok and optional preview images from TikTok's CDN.",
                "muted",
                wrap=True,
            )
        )
        root.addWidget(c3)
        root.addStretch(1)

    def set_update_status(self, text: str) -> None:
        self.update_status.setText(text)
