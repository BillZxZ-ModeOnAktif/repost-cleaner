"""The 'quick mode' script that runs inside the user's OWN browser tab.

The app only hands the script over (clipboard) and opens TikTok in the default
browser. It never reads that browser's cookies or session.
"""
from __future__ import annotations

import sys
import webbrowser
from pathlib import Path

TIKTOK_URL = "https://www.tiktok.com/"


def script_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / "browser_script.js"


def load_script() -> str:
    return script_path().read_text(encoding="utf-8")


def open_in_default_browser(url: str = TIKTOK_URL) -> bool:
    return bool(webbrowser.open(url))
