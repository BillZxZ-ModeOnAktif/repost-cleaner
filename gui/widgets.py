"""Reusable building blocks: cards, pills, log view, control bar, fading stack."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, Signal
from PySide6.QtGui import QColor, QTextCharFormat
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.task_controller import TaskState


def repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def make_button(text: str, variant: str = "", tooltip: str = "") -> QPushButton:
    btn = QPushButton(text)
    if variant:
        btn.setProperty("variant", variant)
    if tooltip:
        btn.setToolTip(tooltip)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def make_label(text: str = "", role: str = "", wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if role:
        lab.setProperty("role", role)
    lab.setWordWrap(wrap)
    return lab


class Card(QFrame):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(18, 16, 18, 16)
        self.layout_.setSpacing(10)


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addWidget(make_label(title, "title"))
        if subtitle:
            lay.addWidget(make_label(subtitle, "muted", wrap=True))


class StatCard(Card):
    def __init__(self, title: str, accent: str, caption: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._accent = accent
        self.title_label = make_label(title, "muted")
        self.value_label = make_label("0", "value")
        self.value_label.setStyleSheet(f"color: {accent};")
        self.caption_label = make_label(caption, "small", wrap=True)
        self.layout_.setSpacing(2)
        self.layout_.addWidget(self.title_label)
        self.layout_.addWidget(self.value_label)
        self.layout_.addWidget(self.caption_label)

    def set_value(self, value: int | str) -> None:
        self.value_label.setText(str(value))

    def set_caption(self, text: str) -> None:
        self.caption_label.setText(text)


class StatusPill(QLabel):
    def __init__(self, text: str = "", tone: str = "idle", parent: Optional[QWidget] = None):
        super().__init__(text, parent)
        self.setObjectName("Pill")
        self.set_status(text, tone)

    def set_status(self, text: str, tone: str) -> None:
        self.setText(text)
        self.setProperty("tone", tone)
        repolish(self)


_LEVEL_COLORS = {"info": "#8b93a7", "success": "#3ecf8e", "warning": "#f5a524", "error": "#ff5d6c"}


class LogView(QPlainTextEdit):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMaximumBlockCount(1500)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)

    def append_entry(self, ts: str, level: str, action: str, message: str) -> None:
        try:
            clock = datetime.fromisoformat(ts).strftime("%H:%M:%S")
        except ValueError:
            clock = ts[-8:]
        cursor = self.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(_LEVEL_COLORS.get(level, "#8b93a7")))
        if self.document().blockCount() > 1 or self.toPlainText():
            cursor.insertBlock()
        cursor.insertText(f"{clock}  [{action}] {message}", fmt)
        self.setTextCursor(cursor)
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())


class ControlBar(QWidget):
    """Start / Pause / Resume / Stop / Retry Failed."""

    start_clicked = Signal()
    pause_clicked = Signal()
    resume_clicked = Signal()
    stop_clicked = Signal()
    retry_clicked = Signal()

    def __init__(self, start_text: str = "Start", parent: Optional[QWidget] = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.start_btn = make_button(start_text, "primary", "Start removing the selected reposts (asks for confirmation first)")
        self.pause_btn = make_button("Pause", "", "Pause at the next safe point")
        self.resume_btn = make_button("Resume", "", "Continue after a pause, or after you handled a CAPTCHA/limit manually")
        self.stop_btn = make_button("Stop", "danger", "Stop safely; items not yet started stay untouched")
        self.retry_btn = make_button("Retry Failed", "", "Retry items that FAILED. Items needing a manual check are never retried automatically")
        for b in (self.start_btn, self.pause_btn, self.resume_btn, self.stop_btn, self.retry_btn):
            lay.addWidget(b)
        lay.addStretch(1)
        self.start_btn.clicked.connect(self.start_clicked)
        self.pause_btn.clicked.connect(self.pause_clicked)
        self.resume_btn.clicked.connect(self.resume_clicked)
        self.stop_btn.clicked.connect(self.stop_clicked)
        self.retry_btn.clicked.connect(self.retry_clicked)
        self.set_state(TaskState.IDLE.value, has_pending=False, has_failed=False)

    def set_state(self, state: str, has_pending: bool, has_failed: bool) -> None:
        idle = state in (TaskState.IDLE.value, TaskState.FINISHED.value, TaskState.STOPPED.value)
        self.start_btn.setEnabled(idle and has_pending)
        self.retry_btn.setEnabled(idle and has_failed)
        self.pause_btn.setEnabled(state == TaskState.RUNNING.value)
        self.resume_btn.setEnabled(state in (TaskState.PAUSED.value, TaskState.BLOCKED.value))
        self.stop_btn.setEnabled(state in (TaskState.RUNNING.value, TaskState.PAUSED.value, TaskState.BLOCKED.value))


class FadeStack(QStackedWidget):
    """QStackedWidget with a short cross-fade when the page changes."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._anim: Optional[QPropertyAnimation] = None

    def set_page(self, index: int) -> None:
        if index == self.currentIndex():
            return
        self.setCurrentIndex(index)
        page = self.currentWidget()
        if page is None:
            return
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(180)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda p=page: p.setGraphicsEffect(None))
        self._anim = anim
        anim.start()
