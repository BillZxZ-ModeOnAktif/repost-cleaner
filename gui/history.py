"""'Activity History': persistent log with CSV export."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gui.bridge import AppBridge
from gui.widgets import PageHeader, make_button, make_label

_LEVEL_COLORS = {"info": "#8b93a7", "success": "#3ecf8e", "warning": "#f5a524", "error": "#ff5d6c"}


class HistoryPage(QWidget):
    def __init__(self, bridge: AppBridge, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.bridge = bridge
        self.service = bridge.service
        self._dirty = True

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addWidget(PageHeader("Activity History", "Everything the app did, kept locally. Export it as CSV any time."))

        bar = QHBoxLayout()
        self.level = QComboBox()
        self.level.addItem("All levels", None)
        for lv in ("success", "info", "warning", "error"):
            self.level.addItem(lv.capitalize(), lv)
        self.refresh_btn = make_button("Refresh")
        self.export_btn = make_button("Export CSV…", "primary")
        self.clear_btn = make_button("Clear History", "danger")
        bar.addWidget(make_label("Show:", "muted"))
        bar.addWidget(self.level)
        bar.addStretch(1)
        bar.addWidget(self.refresh_btn)
        bar.addWidget(self.export_btn)
        bar.addWidget(self.clear_btn)
        root.addLayout(bar)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Time", "Level", "Action", "Video ID", "Message"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        hh = self.table.horizontalHeader()
        for col in range(4):
            hh.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        root.addWidget(self.table, 1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self.refresh)
        bridge.log.connect(self._on_log)
        self.level.currentIndexChanged.connect(self.refresh)
        self.refresh_btn.clicked.connect(self.refresh)
        self.export_btn.clicked.connect(self.export_csv)
        self.clear_btn.clicked.connect(self.confirm_clear)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._dirty:
            self.refresh()

    def _on_log(self, *_: object) -> None:
        self._dirty = True
        if self.isVisible():
            self._timer.start()

    def refresh(self) -> None:
        rows = self.service.db.list_activity(limit=1000, level=self.level.currentData())
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            try:
                when = datetime.fromisoformat(row["ts"]).strftime("%Y-%m-%d %H:%M:%S")
            except ValueError:
                when = row["ts"]
            cells = [when, row["level"], row["action"], row["video_id"], row["message"]]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c == 1:
                    item.setForeground(QBrush(QColor(_LEVEL_COLORS.get(row["level"], "#8b93a7"))))
                self.table.setItem(r, c, item)
        self._dirty = False

    # ---------------------------------------------------------------- actions
    def export_csv(self) -> None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path, _ = QFileDialog.getSaveFileName(self, "Export activity report", f"repost_cleaner_activity_{stamp}.csv", "CSV files (*.csv)")
        if path:
            self.write_csv(path)

    def write_csv(self, path: str) -> int:
        n = self.service.db.export_activity_csv(path)
        self.service.log.info("export", f"Activity report exported ({n} rows).")
        return n

    def confirm_clear(self) -> None:
        answer = QMessageBox.question(
            self, "Clear history", "Delete the whole activity history? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.clear_history()

    def clear_history(self) -> None:
        self.service.db.clear_activity()
        self.refresh()
