import hashlib
import io

import pytest

from core import updater
from core.updater import UpdateError, UpdateInfo, check_for_update, download_installer, is_newer, parse_version

URL = updater.DOWNLOAD_PREFIX + "v9.9.9/RepostCleaner-Setup-9.9.9.exe"
GOOD = b"installer-bytes" * 1000
SHA = hashlib.sha256(GOOD).hexdigest()


def release(**over):
    asset = dict(name="RepostCleaner-Setup-9.9.9.exe", browser_download_url=URL, size=len(GOOD), digest="sha256:" + SHA)
    asset.update(over.pop("asset", {}))
    d = dict(tag_name="v9.9.9", draft=False, prerelease=False, body="notes", assets=[asset])
    d.update(over)
    return lambda url, timeout: d


def test_version_compare():
    assert parse_version("v1.10.0") == (1, 10, 0)
    assert is_newer("v1.10.0", "1.9.9") and not is_newer("1.2.0", "1.2.0") and not is_newer("junk", "1.0.0")


def test_new_release_found_and_old_ignored():
    info = check_for_update("1.2.0", fetch=release())
    assert info and info.version == "9.9.9" and info.sha256 == SHA
    assert check_for_update("9.9.9", fetch=release()) is None
    assert check_for_update("1.0.0", fetch=release(draft=True)) is None
    assert check_for_update("1.0.0", fetch=release(prerelease=True)) is None


def test_missing_digest_or_foreign_url_is_refused():
    with pytest.raises(UpdateError):
        check_for_update("1.0.0", fetch=release(asset={"digest": None}))
    with pytest.raises(UpdateError):
        check_for_update("1.0.0", fetch=release(asset={"browser_download_url": "https://evil.example/RepostCleaner-Setup-9.9.9.exe"}))


def test_unrelated_asset_names_are_ignored():
    assert check_for_update("1.0.0", fetch=release(asset={"name": "malware.exe"})) is None


def test_network_error_is_reported_not_raised_raw():
    def boom(url, timeout):
        raise OSError("offline")

    with pytest.raises(UpdateError):
        check_for_update("1.0.0", fetch=boom)


class FakeResp(io.BytesIO):
    headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def patch_download(monkeypatch, data):
    monkeypatch.setattr(updater.urllib.request, "urlopen", lambda req, timeout=0: FakeResp(data))


def test_download_verifies_hash(tmp_path, monkeypatch):
    patch_download(monkeypatch, GOOD)
    seen = []
    p = download_installer(UpdateInfo("9.9.9", URL, len(GOOD), SHA), tmp_path, lambda d, t: seen.append(d))
    assert p.read_bytes() == GOOD and seen[-1] == len(GOOD)


def test_tampered_download_is_deleted_and_rejected(tmp_path, monkeypatch):
    patch_download(monkeypatch, GOOD[:-1] + b"X")
    with pytest.raises(UpdateError, match="integrity"):
        download_installer(UpdateInfo("9.9.9", URL, len(GOOD), SHA), tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_download_from_foreign_host_refused(tmp_path):
    with pytest.raises(UpdateError):
        download_installer(UpdateInfo("9.9.9", "https://evil.example/x.exe", 1, SHA), tmp_path)


def test_cancel_removes_partial_file(tmp_path, monkeypatch):
    patch_download(monkeypatch, GOOD)
    with pytest.raises(UpdateError):
        download_installer(UpdateInfo("9.9.9", URL, len(GOOD), SHA), tmp_path, cancelled=lambda: True)
    assert list(tmp_path.iterdir()) == []
