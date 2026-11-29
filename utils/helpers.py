"""Small pure helpers (URL parsing, timing, CSV safety)."""
from __future__ import annotations

import random
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Iterable, Optional
from urllib.parse import urljoin, urlparse

TIKTOK_HOSTS = ("www.tiktok.com", "tiktok.com")
_POST_RE = re.compile(r"^/@(?P<user>[A-Za-z0-9_.\-]+)/(?P<kind>video|photo)/(?P<id>\d{6,25})/?$")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass(frozen=True)
class ParsedPost:
    video_id: str
    author: str
    kind: str
    url: str  # canonical: scheme://host/@author/kind/id (no query string)


def parse_post_url(url: str, base: str = "https://www.tiktok.com/") -> Optional[ParsedPost]:
    """Parse a TikTok post URL (absolute or relative). Returns None if it is not
    unambiguously a single video/photo post."""
    if not url or not isinstance(url, str):
        return None
    absolute = urljoin(base, url.strip())
    parts = urlparse(absolute)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    m = _POST_RE.match(parts.path)
    if not m:
        return None
    canonical = f"{parts.scheme}://{parts.netloc}/@{m['user']}/{m['kind']}/{m['id']}"
    return ParsedPost(video_id=m["id"], author=m["user"], kind=m["kind"], url=canonical)


def extract_video_id(url: str) -> Optional[str]:
    parsed = parse_post_url(url)
    return parsed.video_id if parsed else None


def make_url_validator(allowed_hosts: Iterable[str]) -> Callable[[str], bool]:
    hosts = {h.lower() for h in allowed_hosts}

    def validate(url: str) -> bool:
        parsed = parse_post_url(url)
        if not parsed:
            return False
        host = (urlparse(parsed.url).hostname or "").lower()
        return host in hosts

    return validate


is_tiktok_post_url = make_url_validator(TIKTOK_HOSTS)


def jitter(lo: float, hi: float) -> float:
    """Random delay in [lo, hi] so requests are not evenly spaced."""
    if hi < lo:
        lo, hi = hi, lo
    return random.uniform(lo, hi)


def sanitize_csv_cell(value: object) -> str:
    """Neutralise spreadsheet formula injection (titles come from the web)."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def truncate(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"
