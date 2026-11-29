"""File logging plus the user-visible activity log (DB + GUI event)."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from core.events import EventEmitter, EventKind
from database.database import Database

LOGGER_NAME = "repostcleaner"
LEVELS = ("info", "success", "warning", "error")


def setup_logging(logs_dir: Path, level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    if not any(isinstance(h, RotatingFileHandler) for h in logger.handlers):
        Path(logs_dir).mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(Path(logs_dir) / "repost_cleaner.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logger.addHandler(handler)
    return logger


class ActivityLog:
    """Single entry point for anything the user should be able to review later.

    Never pass cookies, tokens or full URLs with query strings into messages.
    """

    def __init__(self, db: Database, emitter: Optional[EventEmitter] = None):
        self._db = db
        self._emitter = emitter
        self._py = logging.getLogger(LOGGER_NAME)

    def log(self, level: str, action: str, message: str, video_id: str = "") -> None:
        if level not in LEVELS:
            level = "info"
        ts, _ = self._db.add_activity(level, action, message, video_id)
        py_level = {"info": logging.INFO, "success": logging.INFO, "warning": logging.WARNING, "error": logging.ERROR}[level]
        self._py.log(py_level, "[%s] %s %s", action, video_id, message)
        if self._emitter:
            self._emitter.emit(EventKind.LOG, ts=ts, level=level, action=action, video_id=video_id, message=message)

    def info(self, action: str, message: str, video_id: str = "") -> None:
        self.log("info", action, message, video_id)

    def success(self, action: str, message: str, video_id: str = "") -> None:
        self.log("success", action, message, video_id)

    def warning(self, action: str, message: str, video_id: str = "") -> None:
        self.log("warning", action, message, video_id)

    def error(self, action: str, message: str, video_id: str = "") -> None:
        self.log("error", action, message, video_id)
