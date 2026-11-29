"""Page selectors and blocker patterns.

TikTok changes its markup regularly. Everything the browser layer needs to
find on a page is listed here as *candidate* selectors; the first visible match
wins. Users can override any key by creating ``selectors.json`` in the app data
folder (Settings -> "Create selector override template").

Selectors used for link collection (``post_link``) must be plain CSS because
they are joined into one ``querySelectorAll`` call. All other keys may use any
Playwright selector syntax (``text=/regex/i``, ``:has-text()``, ...).

IMPORTANT: these defaults are best-effort and have NOT been validated against
the live TikTok site by the authors. Run "Capability Check" in the app first.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DEFAULT_SELECTORS: Dict[str, List[str]] = {
    "login_button": [
        '[data-e2e="top-login-button"]',
        "#header-login-button",
        'button:has-text("Log in")',
        'button:has-text("Masuk")',
    ],
    "nav_profile": [
        '[data-e2e="nav-profile"]',
        'a[data-e2e="nav-profile"]',
    ],
    "edit_profile_button": [
        '[data-e2e="edit-profile-btn"]',
        'button:has-text("Edit profile")',
        'button:has-text("Edit profil")',
    ],
    "reposts_tab": [
        '[data-e2e="repost-tab"]',
        '[role="tab"]:has-text("Reposts")',
        '[role="tab"]:has-text("Posting ulang")',
        'p[role="tab"]:has-text("Reposts")',
    ],
    # Plain CSS only (see module docstring).
    "post_link": [
        '[data-e2e="user-post-item-list"] a[href*="/video/"]',
        '[data-e2e="user-post-item-list"] a[href*="/photo/"]',
    ],
    "share_button": [
        '[data-e2e="share-icon"]',
        'button[aria-label*="Share" i]',
        '[aria-label*="Bagikan" i]',
    ],
    "remove_repost_control": [
        '[data-e2e="remove-repost"]',
        r"text=/^\s*Remove repost\s*$/i",
        r"text=/^\s*Hapus (repost|posting ulang)\s*$/i",
    ],
    "repost_control": [
        '[data-e2e="repost-option"]',
        r"text=/^\s*(Repost|Posting ulang)\s*$/i",
    ],
    # Containers whose text is inspected for rate-limit / checkpoint wording.
    "blocker_text_scope": [
        '[role="dialog"]',
        '[role="alert"]',
        '[aria-modal="true"]',
        '[class*="modal" i]',
        '[class*="toast" i]',
        '[class*="captcha" i]',
        '[id*="captcha" i]',
    ],
}

# kind -> selectors that indicate it (visible match) and lower-case phrases.
DEFAULT_BLOCKERS: Dict[str, Dict[str, List[str]]] = {
    "captcha": {
        "selectors": [
            "#captcha-verify-container",
            ".captcha_verify_container",
            'iframe[src*="captcha" i]',
            '[id*="captcha" i]',
        ],
        "text": [
            "verify to continue",
            "drag the slider",
            "select 2 objects",
            "verifikasi untuk melanjutkan",
            "seret penggeser",
        ],
    },
    "rate_limit": {
        "selectors": [],
        "text": [
            "too many attempts",
            "maximum number of attempts",
            "too frequent",
            "visiting too frequently",
            "try again later",
            "terlalu banyak percobaan",
            "coba lagi nanti",
        ],
    },
    "checkpoint": {
        "selectors": [],
        "text": [
            "suspicious activity",
            "temporarily restricted",
            "account has been restricted",
            "aktivitas mencurigakan",
            "dibatasi sementara",
        ],
    },
}


def load_selectors(override_path: Optional[Path] = None) -> Tuple[Dict[str, List[str]], Dict[str, Dict[str, List[str]]], List[str]]:
    """Return (selectors, blockers, warnings) merging the optional override file.

    A malformed override never crashes the app: the defaults are used and a
    warning string describes what was ignored.
    """
    selectors = {k: list(v) for k, v in DEFAULT_SELECTORS.items()}
    blockers = {k: {kk: list(vv) for kk, vv in v.items()} for k, v in DEFAULT_BLOCKERS.items()}
    warnings: List[str] = []
    if not override_path or not Path(override_path).exists():
        return selectors, blockers, warnings
    try:
        data = json.loads(Path(override_path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top level must be an object")
    except (OSError, ValueError) as exc:
        warnings.append(f"selectors.json ignored: {exc}")
        return selectors, blockers, warnings

    for key, value in (data.get("selectors") or {}).items():
        if key in selectors and isinstance(value, list) and all(isinstance(s, str) and s.strip() for s in value) and value:
            selectors[key] = list(value)
        else:
            warnings.append(f"selectors.json: ignored invalid entry '{key}'")
    for kind, spec in (data.get("blockers") or {}).items():
        if kind in blockers and isinstance(spec, dict):
            for part in ("selectors", "text"):
                val = spec.get(part)
                if isinstance(val, list) and all(isinstance(s, str) for s in val):
                    blockers[kind][part] = list(val)
        else:
            warnings.append(f"selectors.json: ignored invalid blocker '{kind}'")
    return selectors, blockers, warnings


def write_override_template(path: Path) -> Path:
    """Write the current defaults as an editable override file (never overwrites)."""
    path = Path(path)
    if path.exists():
        return path
    path.write_text(
        json.dumps({"selectors": DEFAULT_SELECTORS, "blockers": DEFAULT_BLOCKERS}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return path
