"""Database behaviour, settings safety, URL parsing and CSV export."""
import csv

import pytest

from config.settings import MIN_PROCESS_DELAY, MIN_SCAN_DELAY, Settings
from core.models import RepostItem, RepostStatus
from database.database import Database
from utils.helpers import extract_video_id, is_tiktok_post_url, make_url_validator, parse_post_url, sanitize_csv_cell


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "x.db")
    yield d
    d.close()


def item(i, **kw):
    return RepostItem(video_id=str(1000000 + i), url=f"https://www.tiktok.com/@a/video/{1000000 + i}", **kw)


def test_add_scanned_is_idempotent_and_keeps_status(db):
    assert db.add_scanned([item(1), item(2)]) == 2
    db.set_status(item(1).video_id, RepostStatus.REMOVED)
    assert db.add_scanned([item(1, title="new title"), item(3)]) == 1
    got = db.get_repost(item(1).video_id)
    assert got.status == RepostStatus.REMOVED and got.title == "new title"


def test_counts_and_filtering(db):
    db.add_scanned([item(i, title=f"cat {i}") for i in range(4)])
    db.set_status(item(0).video_id, RepostStatus.FAILED, "x")
    db.set_status(item(1).video_id, RepostStatus.REMOVED)
    c = db.counts()
    assert (c["total"], c["pending"], c["failed"], c["removed"]) == (4, 2, 1, 1)
    assert [r.video_id for r in db.list_reposts([RepostStatus.FAILED])] == [item(0).video_id]
    assert len(db.list_reposts(search="cat 3")) == 1


def test_database_refuses_to_store_credentials(db):
    for key in ("password", "tiktok_cookie", "session_token", "api_secret"):
        with pytest.raises(ValueError):
            db.set_setting(key, "x")
    db.set_setting("theme", "dark")
    assert db.get_setting("theme") == "dark"


def test_database_schema_has_no_credential_columns(db):
    cols = {r[1] for t in ("reposts", "activity", "app_settings") for r in db._conn.execute(f"PRAGMA table_info({t})")}
    assert not any(bad in c for c in cols for bad in ("password", "cookie", "token", "session"))


def test_csv_export_neutralises_formula_injection(db, tmp_path):
    db.add_activity("info", "scan", '=HYPERLINK("http://evil","x")', "1")
    db.add_activity("info", "scan", "normal", "2")
    out = tmp_path / "a.csv"
    assert db.export_activity_csv(out) == 2
    rows = list(csv.reader(open(out, encoding="utf-8-sig")))
    assert rows[0] == ["time", "level", "action", "video_id", "message"]
    assert rows[1][4].startswith("'=") and rows[2][4] == "normal"


def test_clear_activity_keeps_reposts(db):
    db.add_scanned([item(1)])
    db.add_activity("info", "a", "b")
    db.clear_activity()
    assert db.list_activity() == [] and db.counts()["total"] == 1


def test_settings_are_clamped_to_safe_minimums():
    s = Settings(process_delay_min=0.0, process_delay_max=0.0, scan_delay_min=0.0, scan_delay_max=0.0, browser="bogus", theme="neon")
    assert s.process_delay_min >= MIN_PROCESS_DELAY and s.scan_delay_min >= MIN_SCAN_DELAY
    assert s.browser in ("msedge", "chrome") and s.theme == "dark"
    s2 = Settings(process_delay_min=9, process_delay_max=3)
    assert s2.process_delay_max >= s2.process_delay_min


def test_settings_roundtrip_and_garbage_input():
    s = Settings(theme="light", max_consecutive_failures=5)
    assert Settings.from_json(s.to_json()) == s
    assert Settings.from_json("not json") == Settings()
    assert Settings.from_json('{"theme": "light", "evil": 1}').theme == "light"


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://www.tiktok.com/@user.name/video/7234567890123456789", "7234567890123456789"),
        ("https://www.tiktok.com/@user/video/7234567890123456789?is_from_webapp=1", "7234567890123456789"),
        ("/@user/video/7234567890123456789", "7234567890123456789"),
        ("https://www.tiktok.com/@user/photo/7234567890123456789", "7234567890123456789"),
        ("https://www.tiktok.com/@user", None),
        ("https://www.tiktok.com/@user/video/abc", None),
        ("javascript:alert(1)", None),
        ("", None),
    ],
)
def test_video_id_extraction(url, expected):
    assert extract_video_id(url) == expected


def test_url_validation_checks_the_host():
    assert is_tiktok_post_url("https://www.tiktok.com/@a/video/1234567")
    assert not is_tiktok_post_url("https://www.tiktok.com.evil.io/@a/video/1234567")
    assert not is_tiktok_post_url("https://evil.io/@a/video/1234567")
    assert make_url_validator(["127.0.0.1"])("http://127.0.0.1:8000/@a/video/1234567")


def test_parse_post_url_canonicalises():
    p = parse_post_url("https://www.tiktok.com/@a/video/1234567?x=1#frag")
    assert p.url == "https://www.tiktok.com/@a/video/1234567"


def test_csv_sanitiser():
    assert sanitize_csv_cell("=1+1") == "'=1+1"
    assert sanitize_csv_cell("@x") == "'@x"
    assert sanitize_csv_cell("ok") == "ok"
    assert sanitize_csv_cell(None) == ""


def test_username_setting_is_sanitised():
    from config.settings import Settings

    assert Settings(tiktok_username="  @My.Name_1 ").tiktok_username == "My.Name_1"
    assert Settings(tiktok_username="bad name/../x").tiktok_username == ""
    assert Settings(tiktok_username="a" * 65).tiktok_username == ""
