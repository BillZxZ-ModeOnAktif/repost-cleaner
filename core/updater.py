"""Update check + installer download from this project's GitHub Releases.

Privacy: the only request is an anonymous GET to api.github.com (no user data, no
cookies). The download is limited to this repository's release assets over HTTPS and
is verified against the SHA-256 digest GitHub publishes for the asset before it is
ever launched. Nothing is installed without the user pressing the update button.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Tuple

from config.settings import UPDATE_REPO

API_URL = f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest"
DOWNLOAD_PREFIX = f"https://github.com/{UPDATE_REPO}/releases/download/"
ASSET_RE = re.compile(r"^RepostCleaner-Setup-[0-9][0-9.]*\.exe$")
_UA = {"User-Agent": "RepostCleaner-updater", "Accept": "application/vnd.github+json"}


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    url: str
    size: int
    sha256: str
    notes: str = ""


def parse_version(text: str) -> Tuple[int, ...]:
    m = re.match(r"^v?(\d+(?:\.\d+)*)", (text or "").strip())
    return tuple(int(p) for p in m.group(1).split(".")) if m else ()


def is_newer(candidate: str, current: str) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    return bool(a) and bool(b) and a > b


def _http_json(url: str, timeout: float) -> dict:
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https URL
        return json.loads(resp.read().decode("utf-8"))


def check_for_update(current: str, fetch: Callable[[str, float], dict] = _http_json, timeout: float = 8.0) -> Optional[UpdateInfo]:
    """Return UpdateInfo when a newer, verifiable installer exists; None when up to date."""
    try:
        data = fetch(API_URL, timeout)
    except Exception as exc:
        raise UpdateError(f"Could not check for updates: {exc}") from exc
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name", ""))
    if not is_newer(tag, current):
        return None
    for asset in data.get("assets") or []:
        name, url = str(asset.get("name", "")), str(asset.get("browser_download_url", ""))
        if not ASSET_RE.match(name):
            continue
        digest = str(asset.get("digest") or "")
        if not url.startswith(DOWNLOAD_PREFIX) or not digest.startswith("sha256:") or len(digest) != 71:
            raise UpdateError("The new release has no verifiable installer; update skipped for safety.")
        return UpdateInfo(tag.lstrip("v"), url, int(asset.get("size") or 0), digest[7:].lower(), str(data.get("body") or "")[:500])
    return None


def download_installer(
    info: UpdateInfo,
    dest_dir: Path,
    progress: Optional[Callable[[int, int], None]] = None,
    cancelled: Callable[[], bool] = lambda: False,
) -> Path:
    if not info.url.startswith(DOWNLOAD_PREFIX):
        raise UpdateError("Refusing to download from an unexpected address.")
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = dest_dir / Path(info.url).name
    part = final.with_suffix(".part")
    h = hashlib.sha256()
    done = 0
    try:
        req = urllib.request.Request(info.url, headers={"User-Agent": _UA["User-Agent"]})
        with urllib.request.urlopen(req, timeout=30) as resp, open(part, "wb") as out:  # noqa: S310
            total = int(resp.headers.get("Content-Length") or info.size or 0)
            while True:
                if cancelled():
                    raise UpdateError("Download cancelled.")
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if info.size and done != info.size:
            raise UpdateError("Downloaded file has the wrong size.")
        if h.hexdigest() != info.sha256:
            raise UpdateError("Downloaded file failed the integrity check (SHA-256). It was NOT installed.")
        os.replace(part, final)
        return final
    except UpdateError:
        part.unlink(missing_ok=True)
        raise
    except Exception as exc:
        part.unlink(missing_ok=True)
        raise UpdateError(f"Download failed: {exc}") from exc


def launch_installer(installer: Path, relaunch_exe: Optional[Path] = None) -> None:
    """Windows only: run the installer silently, then start the app again. Caller must quit the app."""
    if sys.platform != "win32":
        raise UpdateError("Automatic install is only available on Windows.")
    inst = f'"{installer}" /SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS'
    cmd = inst + (f' && start "" "{relaunch_exe}"' if relaunch_exe else "")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(["cmd", "/c", cmd], creationflags=flags, close_fds=True)  # noqa: S603,S607
