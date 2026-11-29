"""'Repost Manager' page: filterable table with thumbnails and checkboxes."""
from __future__ import annotations

import os
from collections import OrderedDict, deque
from typing import Deque, List, Optional, Set

from PySide6.QtCore import (
    QAbstractTableModel,
    QByteArray,
    QModelIndex,
    QObject,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QBrush, QColor, QPainter, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from core.models import SELECTABLE_STATUSES, RepostItem, RepostStatus
from gui.bridge import AppBridge
from gui.widgets import ControlBar, PageHeader, make_button, make_label

THUMB_SIZE = QSize(48, 64)
_STATUS_COLORS = {
    RepostStatus.FOUND: "#f5a524",
    RepostStatus.REMOVED: "#3ecf8e",
    RepostStatus.FAILED: "#ff5d6c",
    RepostStatus.UNCERTAIN: "#b48cff",
}


def _placeholder() -> QPixmap:
    pm = QPixmap(THUMB_SIZE)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(122, 130, 153, 90))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(0, 0, THUMB_SIZE.width(), THUMB_SIZE.height(), 6, 6)
    p.end()
    return pm


class ThumbnailCache(QObject):
    """Small LRU cache that downloads preview images lazily (max 4 at a time).

    Previews are fetched anonymously (no cookies from the browser profile).
    Set REPOST_CLEANER_NO_THUMBS=1 to disable network access entirely.
    """

    loaded = Signal(str)
    MAX_ACTIVE = 4
    MAX_ENTRIES = 500

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.enabled = os.environ.get("REPOST_CLEANER_NO_THUMBS") != "1"
        self._nam = QNetworkAccessManager(self)
        self._cache: "OrderedDict[str, QPixmap]" = OrderedDict()
        self._queued: Set[str] = set()
        self._queue: Deque[str] = deque()
        self._failed: Set[str] = set()
        self._active = 0
        self.placeholder = _placeholder()

    def get(self, url: str) -> Optional[QPixmap]:
        if not self.enabled or not url or not url.startswith(("http://", "https://")) or url in self._failed:
            return None
        if url in self._cache:
            self._cache.move_to_end(url)
            return self._cache[url]
        if url not in self._queued:
            self._queued.add(url)
            self._queue.append(url)
            self._pump()
        return None

    def _pump(self) -> None:
        while self._active < self.MAX_ACTIVE and self._queue:
            url = self._queue.popleft()
            req = QNetworkRequest(QUrl(url))
            req.setTransferTimeout(8000)
            reply = self._nam.get(req)
            self._active += 1
            reply.finished.connect(lambda r=reply, u=url: self._done(r, u))

    def _done(self, reply: QNetworkReply, url: str) -> None:
        self._active -= 1
        self._queued.discard(url)
        data: QByteArray = reply.readAll()
        ok = reply.error() == QNetworkReply.NetworkError.NoError
        reply.deleteLater()
        pm = QPixmap()
        if ok and pm.loadFromData(data):
            self._cache[url] = pm.scaled(THUMB_SIZE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            while len(self._cache) > self.MAX_ENTRIES:
                self._cache.popitem(last=False)
            self.loaded.emit(url)
        else:
            self._failed.add(url)
        self._pump()


class RepostTableModel(QAbstractTableModel):
    HEADERS = ["", "Preview", "Video", "Creator", "Status", "Details"]

    def __init__(self, thumbs: ThumbnailCache, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._thumbs = thumbs
        self._items: List[RepostItem] = []
        self._rows: List[RepostItem] = []
        self._checked: Set[str] = set()
        self._status_filter: Optional[RepostStatus] = None
        self._text = ""
        self._thumb_timer = QTimer(self)
        self._thumb_timer.setSingleShot(True)
        self._thumb_timer.setInterval(150)
        self._thumb_timer.timeout.connect(self._refresh_thumbs)
        thumbs.loaded.connect(lambda _u: self._thumb_timer.start())

    # ------------------------------------------------------------- data in
    def reload(self, items: List[RepostItem]) -> None:
        self._items = list(items)
        selectable = {i.video_id for i in items if i.status in SELECTABLE_STATUSES}
        self._checked &= selectable  # drop selections that are no longer allowed
        self._apply_filter()

    def set_filter(self, status: Optional[RepostStatus], text: str = "") -> None:
        self._status_filter = status
        self._text = text.strip().lower()
        self._apply_filter()

    def _apply_filter(self) -> None:
        def match(i: RepostItem) -> bool:
            if self._status_filter and i.status != self._status_filter:
                return False
            if self._text and self._text not in f"{i.title} {i.author} {i.video_id}".lower():
                return False
            return True

        self.beginResetModel()
        self._rows = [i for i in self._items if match(i)]
        self.endResetModel()

    def _refresh_thumbs(self) -> None:
        if self._rows:
            self.dataChanged.emit(self.index(0, 1), self.index(len(self._rows) - 1, 1), [Qt.ItemDataRole.DecorationRole])

    # ----------------------------------------------------------- selection
    @staticmethod
    def _selectable(item: RepostItem) -> bool:
        return item.status in SELECTABLE_STATUSES

    def checked_ids(self) -> List[str]:
        return [i.video_id for i in self._items if i.video_id in self._checked]

    def select_all(self) -> None:
        """Ticks every *visible* item that is allowed to be processed."""
        self._checked |= {i.video_id for i in self._rows if self._selectable(i)}
        self._emit_checks()

    def clear_selection(self) -> None:
        self._checked.clear()
        self._emit_checks()

    def _emit_checks(self) -> None:
        if self._rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self._rows) - 1, 0), [Qt.ItemDataRole.CheckStateRole])
        self.selection_changed()

    def selection_changed(self) -> None:  # hook, replaced by the page
        pass

    def shown_count(self) -> int:
        return len(self._rows)

    # ------------------------------------------------------------ Qt model
    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.HEADERS[section]
        return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if index.column() == 0 and self._selectable(self._rows[index.row()]):
            base |= Qt.ItemFlag.ItemIsUserCheckable
        return base

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        item, col = self._rows[index.row()], index.column()
        if col == 0 and role == Qt.ItemDataRole.CheckStateRole and self._selectable(item):
            return Qt.CheckState.Checked if item.video_id in self._checked else Qt.CheckState.Unchecked
        if col == 1 and role == Qt.ItemDataRole.DecorationRole:
            return self._thumbs.get(item.thumbnail_url) or self._thumbs.placeholder
        if role == Qt.ItemDataRole.DisplayRole:
            if col == 2:
                return item.title or f"(no title) {item.video_id}"
            if col == 3:
                return f"@{item.author}" if item.author else ""
            if col == 4:
                return item.status.label
            if col == 5:
                return item.error
        if role == Qt.ItemDataRole.ToolTipRole:
            return item.url if col == 2 else (item.error if col == 5 else None)
        if role == Qt.ItemDataRole.ForegroundRole and col == 4:
            return QBrush(QColor(_STATUS_COLORS[item.status]))
        return None

    def setData(self, index: QModelIndex, value, role: int = Qt.ItemDataRole.EditRole) -> bool:
        if index.column() == 0 and role == Qt.ItemDataRole.CheckStateRole:
            item = self._rows[index.row()]
            if not self._selectable(item):
                return False
            if Qt.CheckState(value) == Qt.CheckState.Checked:
                self._checked.add(item.video_id)
            else:
                self._checked.discard(item.video_id)
            self.dataChanged.emit(index, index, [Qt.ItemDataRole.CheckStateRole])
            self.selection_changed()
            return True
        return False


class ConfirmRemovalDialog(QDialog):
    """Explicit confirmation required before any change is made on TikTok."""

    def __init__(self, count: int, retry: bool = False, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Confirm removal")
        self.setModal(True)
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 20)
        lay.setSpacing(12)
        lay.addWidget(make_label(f"Remove {count} repost{'s' if count != 1 else ''}?", "title"))
        lay.addWidget(
            make_label(
                "This uses TikTok's own <b>Remove repost</b> control on <b>your account</b>. Original videos by other creators are not touched.<br><br>"
                "• Items are processed one at a time, with pauses between them.<br>"
                "• Each result is verified from the page; unclear results are marked for manual check and never repeated.<br>"
                "• If TikTok shows a CAPTCHA or limit, everything pauses until you handle it yourself.<br>"
                "• You can Pause or Stop at any time." + ("<br>• Only items that previously FAILED are retried." if retry else ""),
                "muted",
                wrap=True,
            )
        )
        self.understand = QCheckBox("I understand and want to proceed")
        lay.addWidget(self.understand)
        row = QHBoxLayout()
        row.addStretch(1)
        self.cancel_button = make_button("Cancel")
        self.confirm_button = make_button(f"Remove {count}", "danger")
        self.confirm_button.setEnabled(False)
        self.confirm_button.setDefault(False)
        self.cancel_button.setDefault(True)
        row.addWidget(self.cancel_button)
        row.addWidget(self.confirm_button)
        lay.addLayout(row)
        self.understand.toggled.connect(self.confirm_button.setEnabled)
        self.cancel_button.clicked.connect(self.reject)
        self.confirm_button.clicked.connect(self.accept)


class RepostManagerPage(QWidget):
    start_requested = Signal(list)   # selected video ids
    retry_requested = Signal()

    def __init__(self, bridge: AppBridge, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.bridge = bridge
        self.service = bridge.service
        self._state = "idle"

        self.thumbs = ThumbnailCache(self)
        self.model = RepostTableModel(self.thumbs, self)
        self.model.selection_changed = self._update_selection_label  # type: ignore[method-assign]

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addWidget(PageHeader("Repost Manager", "Choose which reposts to remove. Only Pending and Failed items can be selected."))

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search title, creator or ID…")
        self.search.setClearButtonEnabled(True)
        self.filter = QComboBox()
        self.filter.addItem("All statuses", None)
        for status in (RepostStatus.FOUND, RepostStatus.FAILED, RepostStatus.UNCERTAIN, RepostStatus.REMOVED):
            self.filter.addItem(status.label, status)
        self.select_all_btn = make_button("Select All")
        self.clear_btn = make_button("Clear Selection")
        self.refresh_btn = make_button("Refresh Scan", tooltip="Run a new read-only scan")
        bar.addWidget(self.search, 1)
        bar.addWidget(self.filter)
        bar.addWidget(self.select_all_btn)
        bar.addWidget(self.clear_btn)
        bar.addWidget(self.refresh_btn)
        root.addLayout(bar)

        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setIconSize(THUMB_SIZE)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(70)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(0, 44)
        self.table.setColumnWidth(1, 64)
        self.table.setColumnWidth(5, 260)
        root.addWidget(self.table, 1)

        self.empty_label = make_label("No reposts yet. Run a scan first (Scan Reposts).", "muted")
        root.addWidget(self.empty_label)

        foot = QHBoxLayout()
        self.selected_label = make_label("0 selected", "muted")
        foot.addWidget(self.selected_label)
        foot.addStretch(1)
        root.addLayout(foot)
        self.controls = ControlBar("Remove Selected…")
        root.addWidget(self.controls)

        # wiring
        self.search.textChanged.connect(self._filter_changed)
        self.filter.currentIndexChanged.connect(self._filter_changed)
        self.select_all_btn.clicked.connect(self.model.select_all)
        self.clear_btn.clicked.connect(self.model.clear_selection)
        self.refresh_btn.clicked.connect(self.service.start_scan)
        self.controls.start_clicked.connect(self._start_clicked)
        self.controls.retry_clicked.connect(self.retry_requested)
        self.controls.pause_clicked.connect(self.service.pause)
        self.controls.resume_clicked.connect(self.service.resume)
        self.controls.stop_clicked.connect(self.service.stop)
        bridge.data_changed.connect(self.reload)
        bridge.state_changed.connect(lambda s, t: self.set_state(s))
        self.reload()

    # ----------------------------------------------------------------- data
    def reload(self) -> None:
        scroll = self.table.verticalScrollBar().value()
        self.model.reload(self.service.db.list_reposts())
        self.table.verticalScrollBar().setValue(scroll)
        self.empty_label.setVisible(self.service.counts()["total"] == 0)
        self._update_selection_label()
        self._update_controls()

    def _filter_changed(self, *_: object) -> None:
        self.model.set_filter(self.filter.currentData(), self.search.text())
        self._update_selection_label()

    def _update_selection_label(self) -> None:
        self.selected_label.setText(f"{len(self.model.checked_ids())} selected · {self.model.shown_count()} shown")
        self._update_controls()

    def _update_controls(self) -> None:
        c = self.service.counts()
        self.controls.set_state(self._state, has_pending=bool(self.model.checked_ids()), has_failed=c["failed"] > 0)

    def set_state(self, state: str) -> None:
        self._state = state
        self._update_controls()

    def selected_ids(self) -> List[str]:
        return self.model.checked_ids()

    def _start_clicked(self) -> None:
        ids = self.selected_ids()
        if ids:
            self.start_requested.emit(ids)
