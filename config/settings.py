"""Application constants, filesystem locations and user-tunable settings.

Nothing in here ever stores authentication data (passwords, cookies, tokens).
The browser session lives in a separate Chromium profile directory that is
managed by the browser itself and never leaves the local machine.
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Dict, Optional

APP_NAME = "Repost Cleaner"
APP_ID = "RepostCleaner"
APP_VERSION = "1.2.0"
TIKTOK_HOME = "https://www.tiktok.com/"
UPDATE_REPO = "BillZxZ-ModeOnAktif/repost-cleaner"   # GitHub Releases source for updates (must be public)

# key -> label shown in the UI. "chromium" is the browser bundled with Playwright.
BROWSER_CHOICES: Dict[str, str] = {
    "msedge": "Microsoft Edge (installed)",
    "chrome": "Google Chrome (installed)",
    "chromium": "Chromium (Playwright)",
}
THEME_CHOICES: Dict[str, str] = {"dark": "Dark", "light": "Light"}

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")

# Hard floors so a settings file cannot be edited into hammering TikTok.
MIN_SCAN_DELAY = 0.8
MIN_PROCESS_DELAY = 2.0


def available_browsers() -> Dict[str, str]:
    """Browsers offered in the UI. Playwright's bundled Chromium is not shipped
    inside the packaged EXE, so it is only offered when running from source."""
    if getattr(sys, "frozen", False):
        return {k: v for k, v in BROWSER_CHOICES.items() if k != "chromium"}
    return dict(BROWSER_CHOICES)


def default_browser() -> str:
    return "msedge" if sys.platform == "win32" else "chrome"


@dataclass(frozen=True)
class AppPaths:
    root: Path
    db_path: Path
    browser_profile: Path
    logs_dir: Path
    selectors_override: Path


def protect_dir(path: Path) -> None:
    """Restrict a directory to the current user where the OS supports it.

    On Windows the per-user %APPDATA% ACL already limits access to the owner,
    so there is nothing to do there.
    """
    try:
        if os.name == "posix":
            os.chmod(path, 0o700)
    except OSError:
        pass


def app_data_root() -> Path:
    override = os.environ.get("REPOST_CLEANER_HOME")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_ID


def get_paths(root: Optional[Path] = None) -> AppPaths:
    root = Path(root) if root else app_data_root()
    paths = AppPaths(
        root=root,
        db_path=root / "repost_cleaner.db",
        browser_profile=root / "browser_profile",
        logs_dir=root / "logs",
        selectors_override=root / "selectors.json",
    )
    for d in (paths.root, paths.browser_profile, paths.logs_dir):
        d.mkdir(parents=True, exist_ok=True)
    protect_dir(paths.root)
    protect_dir(paths.browser_profile)
    return paths


@dataclass
class Settings:
    browser: str = ""
    theme: str = "dark"
    # Optional fallback when the profile link cannot be read from the page (a public name, not a secret)
    tiktok_username: str = ""
    auto_check_updates: bool = True
    # Scan behaviour
    scan_delay_min: float = 1.5
    scan_delay_max: float = 3.0
    scan_max_idle_rounds: int = 4
    scan_max_items: int = 5000
    # Removal behaviour
    process_delay_min: float = 4.0
    process_delay_max: float = 9.0
    max_consecutive_failures: int = 3
    action_timeout: float = 10.0
    post_click_wait: float = 2.5

    def __post_init__(self) -> None:
        if not self.browser:
            self.browser = default_browser()
        self.normalize()

    def normalize(self) -> "Settings":
        """Clamp values into safe ranges. Returns self for chaining."""
        if self.browser not in BROWSER_CHOICES:
            self.browser = default_browser()
        if self.theme not in THEME_CHOICES:
            self.theme = "dark"
        name = str(self.tiktok_username or "").strip().lstrip("@").strip()
        self.tiktok_username = name if USERNAME_RE.match(name) else ""
        self.scan_delay_min = max(MIN_SCAN_DELAY, float(self.scan_delay_min))
        self.scan_delay_max = max(self.scan_delay_min, float(self.scan_delay_max))
        self.process_delay_min = max(MIN_PROCESS_DELAY, float(self.process_delay_min))
        self.process_delay_max = max(self.process_delay_min, float(self.process_delay_max))
        self.scan_max_idle_rounds = max(2, int(self.scan_max_idle_rounds))
        self.scan_max_items = max(1, int(self.scan_max_items))
        self.max_consecutive_failures = max(1, int(self.max_consecutive_failures))
        self.action_timeout = max(2.0, float(self.action_timeout))
        self.post_click_wait = max(0.5, float(self.post_click_wait))
        return self

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: Optional[str]) -> "Settings":
        if not raw:
            return cls()
        try:
            data: Dict[str, Any] = json.loads(raw)
        except (TypeError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        clean = {k: v for k, v in data.items() if k in known}
        try:
            return cls(**clean)
        except (TypeError, ValueError):
            return cls()
