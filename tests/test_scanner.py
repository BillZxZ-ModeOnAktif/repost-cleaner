"""Repost scanning, duplicate detection, login/profile checks."""
import pytest

from conftest import run
from core.errors import NotLoggedIn, ProfileMismatch
from core.events import EventKind
from core.models import RawItem, RepostStatus
from mocks import MockDriver, post_url, vid


def test_scan_collects_all_items_with_infinite_scroll(core):
    c = core(MockDriver(count=10, page_size=4))
    result = run(c.scanner.scan())
    assert result.complete and result.seen == 10 and result.new_items == 10
    assert c.db.counts()["total"] == 10
    assert c.driver.calls.count(("scroll", None)) >= 2  # scrolled gradually, not in one jump


def test_duplicates_in_page_and_across_scrolls_are_not_added_twice(core):
    d = MockDriver(count=6, page_size=3)
    d.duplicate_results = True
    c = core(d)
    result = run(c.scanner.scan())
    assert result.seen == 6
    assert len(c.db.list_reposts()) == 6


def test_rescan_reports_zero_new_items(core):
    c = core(MockDriver(count=5, page_size=5))
    run(c.scanner.scan())
    again = run(c.scanner.scan())
    assert again.seen == 5 and again.new_items == 0
    assert c.db.counts()["total"] == 5


def test_invalid_or_ambiguous_urls_are_never_recorded(core):
    d = MockDriver(count=2, page_size=2)
    d.extra_raw = [
        RawItem(url="https://www.tiktok.com/@x/video/abc"),            # not numeric
        RawItem(url="https://evil.example.com/@x/video/7000000000000000099"),  # wrong host
        RawItem(url="https://www.tiktok.com/@x"),                        # profile, not a post
        RawItem(url=""),
    ]
    c = core(d)
    result = run(c.scanner.scan())
    assert result.seen == 2


def test_not_logged_in_raises_and_scans_nothing(core):
    c = core(MockDriver(logged_in=False))
    with pytest.raises(NotLoggedIn):
        run(c.scanner.scan())
    assert c.db.counts()["total"] == 0


def test_profile_that_is_not_provably_own_aborts(core):
    c = core(MockDriver(own_profile=False))
    with pytest.raises(ProfileMismatch):
        run(c.scanner.scan())
    assert ("open_reposts_tab", None) not in c.driver.calls


def test_missing_reposts_tab_is_reported_not_crashed(core):
    c = core(MockDriver(tab_available=False))
    result = run(c.scanner.scan())
    assert result.tab_available is False and result.seen == 0 and "Reposts tab" in result.reason


def test_max_items_limit_stops_scan_and_is_not_marked_complete(core):
    c = core(MockDriver(count=50, page_size=5), scan_max_items=10)
    result = run(c.scanner.scan())
    assert not result.complete and 10 <= result.seen < 50


def test_scan_progress_events_are_emitted(core):
    c = core(MockDriver(count=6, page_size=3))
    run(c.scanner.scan())
    progress = [e for e in c.events if e.kind == EventKind.SCAN_PROGRESS]
    assert progress and progress[-1].data["seen"] == 6


def test_full_rescan_reconciles_uncertain_items(core):
    d = MockDriver(count=4, page_size=4)
    c = core(d)
    run(c.scanner.scan())
    c.db.set_status(vid(0), RepostStatus.UNCERTAIN, "unknown")   # gone from the list below
    c.db.set_status(vid(1), RepostStatus.UNCERTAIN, "unknown")   # still present
    d.posts = [p for p in d.posts if not p.endswith(vid(0))]
    d.loaded = d.page_size
    run(c.scanner.scan())
    assert c.db.get_repost(vid(0)).status == RepostStatus.REMOVED
    assert c.db.get_repost(vid(1)).status == RepostStatus.FOUND


def test_empty_tab_does_not_wipe_stored_data(core):
    d = MockDriver(count=3, page_size=3)
    c = core(d)
    run(c.scanner.scan())
    c.db.set_status(vid(0), RepostStatus.UNCERTAIN, "x")
    d.posts = []
    d.loaded = 0
    run(c.scanner.scan())
    assert c.db.counts()["total"] == 3
    assert c.db.get_repost(vid(0)).status == RepostStatus.UNCERTAIN


def test_slow_loading_page_is_not_mistaken_for_the_end_of_the_list(core):
    d = MockDriver(count=12, page_size=3)
    d.sparse_every = 4          # new items only appear every 4th scroll; idle limit is only 2 rounds
    c = core(d)
    result = run(c.scanner.scan())
    assert result.complete and result.seen == 12


def test_endless_page_without_new_items_still_terminates(core):
    d = MockDriver(count=3, page_size=3)

    async def always_moves():
        return True

    d.scroll_for_more = always_moves
    c = core(d)
    result = run(c.scanner.scan())
    assert not result.complete and "without any new item" in result.reason
