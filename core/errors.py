"""Exception types. Each one maps to a clear, user-presentable condition."""
from __future__ import annotations

from typing import Optional

from core.models import BlockerKind


class RepostCleanerError(Exception):
    """Base class."""


class StopRequested(RepostCleanerError):
    """Raised at a safe checkpoint when the user pressed Stop."""


class TaskAlreadyRunning(RepostCleanerError):
    pass


class ConfirmationRequired(RepostCleanerError):
    """Removal was requested without explicit user confirmation."""


class BrowserNotReady(RepostCleanerError):
    """The browser is not open (or was closed by the user)."""


class BrowserLaunchError(RepostCleanerError):
    pass


class NotLoggedIn(RepostCleanerError):
    pass


class ProfileMismatch(RepostCleanerError):
    """The opened profile is not provably the logged-in user's own profile."""


class SelectorError(RepostCleanerError):
    """A required page element was not found - TikTok's layout may have changed."""

    def __init__(self, key: str, detail: str = ""):
        self.key = key
        self.detail = detail
        super().__init__(f"Element '{key}' not found on the page. {detail}".strip())


class BlockerDetected(RepostCleanerError):
    def __init__(self, kind: BlockerKind, detail: Optional[str] = None):
        self.kind = kind
        super().__init__(detail or kind.message)
