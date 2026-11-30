from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, List

import pytest

# Make the project importable and force a headless Qt platform before Qt loads.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from config.settings import Settings  # noqa: E402
from core.events import EventEmitter  # noqa: E402
from core.repost_manager import RepostRemover  # noqa: E402
from core.task_controller import TaskController  # noqa: E402
from core.tiktok_scanner import TikTokScanner  # noqa: E402
from database.database import Database  # noqa: E402
from mocks import MockDriver  # noqa: E402
from utils.helpers import is_tiktok_post_url  # noqa: E402
from utils.logger import ActivityLog  # noqa: E402


def fast_settings(**overrides: Any) -> Settings:
    """Settings with delays removed. Set *after* construction because the
    constructor clamps delays to the production safety floor."""
    s = Settings()
    s.scan_delay_min = s.scan_delay_max = 0.0
    s.process_delay_min = s.process_delay_max = 0.0
    s.scan_max_idle_rounds = 2
    s.post_click_wait = 0.0
    s.auto_check_updates = False        # tests must never touch the network
    for k, v in overrides.items():
        setattr(s, k, v)
    return s


@pytest.fixture
def core(tmp_path):
    """Scanner + remover wired to a MockDriver and a temp database."""

    def build(driver: MockDriver | None = None, **settings: Any) -> SimpleNamespace:
        driver = driver or MockDriver()
        emitter = EventEmitter()
        events: List[Any] = []
        emitter.subscribe(events.append)
        db = Database(tmp_path / f"t{len(list(tmp_path.iterdir()))}.db")
        cfg = fast_settings(**settings)
        ctl = TaskController(emitter)
        ctl.poll_interval = 0.005
        log = ActivityLog(db, emitter)
        args = (driver, db, lambda: cfg, ctl, log, emitter, is_tiktok_post_url)
        return SimpleNamespace(
            driver=driver, db=db, cfg=cfg, ctl=ctl, log=log, emitter=emitter, events=events,
            scanner=TikTokScanner(*args), remover=RepostRemover(*args),
        )

    return build


def run(coro):
    return asyncio.run(coro)


os.environ.setdefault("REPOST_CLEANER_NO_THUMBS", "1")  # never hit the network from GUI tests
