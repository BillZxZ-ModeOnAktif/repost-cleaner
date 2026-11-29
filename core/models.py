"""Plain data types shared by every layer. No Qt, no Playwright in here."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


class RepostStatus(str, Enum):
    FOUND = "found"          # discovered by a scan, not touched yet ("pending")
    REMOVED = "removed"      # removal performed AND verified from the page
    FAILED = "failed"        # removal not performed (or verifiably did not work); safe to retry
    UNCERTAIN = "uncertain"  # a click may have happened but the result is unknown; never auto-retried

    @property
    def label(self) -> str:
        return {
            "found": "Pending",
            "removed": "Removed",
            "failed": "Failed",
            "uncertain": "Needs manual check",
        }[self.value]


# Only these may be ticked / sent to the removal workflow.
SELECTABLE_STATUSES = (RepostStatus.FOUND, RepostStatus.FAILED)


@dataclass
class RepostItem:
    video_id: str
    url: str
    title: str = ""
    author: str = ""
    thumbnail_url: str = ""
    status: RepostStatus = RepostStatus.FOUND
    error: str = ""
    scanned_at: str = ""
    updated_at: str = ""


@dataclass(frozen=True)
class RawItem:
    """What a driver reads off the page for one grid entry."""
    url: str
    title: str = ""
    thumbnail_url: str = ""


class ShareMenuState(str, Enum):
    REMOVE_AVAILABLE = "remove_available"  # "Remove repost" visible -> currently reposted
    REPOST_AVAILABLE = "repost_available"  # plain "Repost" visible -> NOT reposted
    UNKNOWN = "unknown"                    # menu opened but neither control found
    NO_MENU = "no_menu"                    # share button not found


class BlockerKind(str, Enum):
    CAPTCHA = "captcha"
    RATE_LIMIT = "rate_limit"
    CHECKPOINT = "checkpoint"
    LOGIN_REQUIRED = "login_required"

    @property
    def message(self) -> str:
        return {
            "captcha": "TikTok is asking for a CAPTCHA / verification.",
            "rate_limit": "TikTok signalled a rate limit or 'try again later'.",
            "checkpoint": "TikTok shows an account checkpoint or activity restriction.",
            "login_required": "You are not logged in (login prompt detected).",
        }[self.value]


@dataclass
class ScanResult:
    seen: int = 0
    new_items: int = 0
    rounds: int = 0
    complete: bool = False
    tab_available: bool = True
    reason: str = ""


@dataclass
class RemovalSummary:
    total: int = 0
    removed: int = 0
    failed: int = 0
    uncertain: int = 0
    skipped: int = 0
    stopped: bool = False
    reason: str = ""


@dataclass
class CapabilityReport:
    """Result of the read-only 'Capability Check'. Nothing is changed on TikTok."""
    logged_in: bool = False
    own_profile: bool = False
    reposts_tab: bool = False
    items_visible: int = 0
    remove_control: Optional[bool] = None  # None = could not be tested
    notes: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.logged_in and self.own_profile and self.reposts_tab and self.items_visible > 0 and self.remove_control is True
