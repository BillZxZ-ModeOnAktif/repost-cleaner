"""SQLite persistence for reposts, the activity log and app settings.

Authentication material is deliberately unsupported: ``set_setting`` refuses
keys that look like credentials, and no table has a column for them.
"""
from __future__ import annotations

import csv
import sqlite3
import threading
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from core.models import RepostItem, RepostStatus
from utils.helpers import now_iso, sanitize_csv_cell

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reposts (
    video_id      TEXT PRIMARY KEY,
    url           TEXT NOT NULL,
    title         TEXT NOT NULL DEFAULT '',
    author        TEXT NOT NULL DEFAULT '',
    thumbnail_url TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'found',
    error         TEXT NOT NULL DEFAULT '',
    scanned_at    TEXT NOT NULL DEFAULT '',
    updated_at    TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_reposts_status ON reposts(status);
CREATE TABLE IF NOT EXISTS activity (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       TEXT NOT NULL,
    level    TEXT NOT NULL,
    action   TEXT NOT NULL,
    video_id TEXT NOT NULL DEFAULT '',
    message  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS app_settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

_FORBIDDEN_KEY_PARTS = ("password", "passwd", "cookie", "token", "session", "secret", "auth")


class Database:
    def __init__(self, path: Path | str):
        self._path = str(path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            if self._path != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.executescript(_SCHEMA)
            self._conn.commit()
        self._on_change: Optional[Callable[[], None]] = None

    # ------------------------------------------------------------------ misc
    def set_on_change(self, callback: Optional[Callable[[], None]]) -> None:
        self._on_change = callback

    def _changed(self) -> None:
        cb = self._on_change
        if cb:
            try:
                cb()
            except Exception:
                pass

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --------------------------------------------------------------- reposts
    @staticmethod
    def _row_to_item(row: sqlite3.Row) -> RepostItem:
        return RepostItem(
            video_id=row["video_id"],
            url=row["url"],
            title=row["title"],
            author=row["author"],
            thumbnail_url=row["thumbnail_url"],
            status=RepostStatus(row["status"]),
            error=row["error"],
            scanned_at=row["scanned_at"],
            updated_at=row["updated_at"],
        )

    def add_scanned(self, items: Iterable[RepostItem]) -> int:
        """Insert newly discovered items. Existing rows keep their status; only
        missing metadata is filled in. Returns how many rows were new."""
        ts = now_iso()
        new = 0
        with self._lock:
            for it in items:
                exists = self._conn.execute("SELECT 1 FROM reposts WHERE video_id=?", (it.video_id,)).fetchone()
                if exists:
                    self._conn.execute(
                        """UPDATE reposts SET
                               url = ?,
                               title = CASE WHEN ? <> '' THEN ? ELSE title END,
                               author = CASE WHEN ? <> '' THEN ? ELSE author END,
                               thumbnail_url = CASE WHEN ? <> '' THEN ? ELSE thumbnail_url END
                           WHERE video_id = ?""",
                        (it.url, it.title, it.title, it.author, it.author, it.thumbnail_url, it.thumbnail_url, it.video_id),
                    )
                else:
                    self._conn.execute(
                        """INSERT INTO reposts(video_id,url,title,author,thumbnail_url,status,error,scanned_at,updated_at)
                           VALUES(?,?,?,?,?,?,?,?,?)""",
                        (it.video_id, it.url, it.title, it.author, it.thumbnail_url, RepostStatus.FOUND.value, "", ts, ts),
                    )
                    new += 1
            self._conn.commit()
        self._changed()
        return new

    def get_repost(self, video_id: str) -> Optional[RepostItem]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM reposts WHERE video_id=?", (video_id,)).fetchone()
        return self._row_to_item(row) if row else None

    def list_reposts(self, statuses: Optional[Sequence[RepostStatus]] = None, search: str = "") -> List[RepostItem]:
        sql = "SELECT * FROM reposts"
        clauses: List[str] = []
        params: List[object] = []
        if statuses:
            clauses.append("status IN (%s)" % ",".join("?" * len(statuses)))
            params.extend(s.value for s in statuses)
        if search:
            clauses.append("(title LIKE ? OR author LIKE ? OR video_id LIKE ?)")
            like = f"%{search}%"
            params.extend([like, like, like])
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY scanned_at ASC, rowid ASC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [self._row_to_item(r) for r in rows]

    def set_status(self, video_id: str, status: RepostStatus, error: str = "") -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE reposts SET status=?, error=?, updated_at=? WHERE video_id=?",
                (status.value, error, now_iso(), video_id),
            )
            self._conn.commit()
        self._changed()

    def counts(self) -> Dict[str, int]:
        with self._lock:
            rows = self._conn.execute("SELECT status, COUNT(*) c FROM reposts GROUP BY status").fetchall()
        by = {r["status"]: r["c"] for r in rows}
        out = {s.value: by.get(s.value, 0) for s in RepostStatus}
        out["total"] = sum(out.values())
        out["pending"] = out[RepostStatus.FOUND.value]
        return out

    def reconcile_full_scan(self, seen_ids: Set[str]) -> Dict[str, int]:
        """Apply the result of a *complete* scan (reached the end of the list).

        - uncertain & absent  -> removed (the page itself confirms it is gone)
        - uncertain & present -> found   (still reposted; user decides again)
        - removed   & present -> found   (it came back)
        - found/failed & absent -> row deleted (no longer a repost)
        """
        stats = {"confirmed_removed": 0, "back_to_pending": 0, "dropped": 0}
        ts = now_iso()
        with self._lock:
            rows = self._conn.execute("SELECT video_id, status FROM reposts").fetchall()
            for r in rows:
                vid, status = r["video_id"], r["status"]
                present = vid in seen_ids
                if status == RepostStatus.UNCERTAIN.value:
                    if present:
                        self._conn.execute("UPDATE reposts SET status='found', error='', updated_at=? WHERE video_id=?", (ts, vid))
                        stats["back_to_pending"] += 1
                    else:
                        self._conn.execute(
                            "UPDATE reposts SET status='removed', error='Confirmed gone by a full rescan', updated_at=? WHERE video_id=?",
                            (ts, vid),
                        )
                        stats["confirmed_removed"] += 1
                elif status == RepostStatus.REMOVED.value and present:
                    self._conn.execute("UPDATE reposts SET status='found', error='Reappeared in rescan', updated_at=? WHERE video_id=?", (ts, vid))
                    stats["back_to_pending"] += 1
                elif status in (RepostStatus.FOUND.value, RepostStatus.FAILED.value) and not present:
                    self._conn.execute("DELETE FROM reposts WHERE video_id=?", (vid,))
                    stats["dropped"] += 1
            self._conn.commit()
        self._changed()
        return stats

    def clear_reposts(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM reposts")
            self._conn.commit()
        self._changed()

    # -------------------------------------------------------------- activity
    def add_activity(self, level: str, action: str, message: str, video_id: str = "") -> Tuple[str, int]:
        ts = now_iso()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO activity(ts,level,action,video_id,message) VALUES(?,?,?,?,?)",
                (ts, level, action, video_id, message),
            )
            self._conn.commit()
            return ts, int(cur.lastrowid)

    def list_activity(self, limit: int = 500, level: Optional[str] = None) -> List[sqlite3.Row]:
        sql = "SELECT * FROM activity"
        params: List[object] = []
        if level:
            sql += " WHERE level=?"
            params.append(level)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def clear_activity(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM activity")
            self._conn.commit()

    def export_activity_csv(self, path: Path | str) -> int:
        """Write the whole activity log to CSV (Excel-friendly). Returns row count."""
        with self._lock:
            rows = self._conn.execute("SELECT * FROM activity ORDER BY id ASC").fetchall()
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.writer(fh)
            writer.writerow(["time", "level", "action", "video_id", "message"])
            for r in rows:
                writer.writerow([sanitize_csv_cell(r[c]) for c in ("ts", "level", "action", "video_id", "message")])
        return len(rows)

    # -------------------------------------------------------------- settings
    def set_setting(self, key: str, value: str) -> None:
        lowered = key.lower()
        if any(part in lowered for part in _FORBIDDEN_KEY_PARTS):
            raise ValueError(f"Refusing to store '{key}': authentication data is never persisted")
        with self._lock:
            self._conn.execute(
                "INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
            self._conn.commit()

    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        with self._lock:
            row = self._conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default
