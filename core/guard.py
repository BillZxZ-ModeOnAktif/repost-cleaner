"""Shared safe-checkpoint: honour pause/stop, and halt on CAPTCHA / limits."""
from __future__ import annotations

from core.driver import PageDriver
from core.events import EventEmitter, EventKind
from core.task_controller import TaskController
from utils.logger import ActivityLog


async def safe_checkpoint(controller: TaskController, driver: PageDriver, log: ActivityLog, emitter: EventEmitter) -> None:
    """Call between steps. Never tries to solve or bypass anything: when TikTok
    shows a verification or limit, automation stops and waits for the user to
    handle it in the browser and press Resume."""
    await controller.checkpoint()
    while True:
        kind = await driver.detect_blocker()
        if kind is None:
            return
        controller.enter_blocked(kind)
        log.warning("blocked", f"{kind.message} Automation is paused - resolve it manually in the browser, then press Resume.")
        emitter.emit(EventKind.BLOCKED, kind=kind.value, message=kind.message)
        await controller.wait_for_resume()
