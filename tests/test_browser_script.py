"""Runs assets/browser_script.js in real Chromium against a tiny SPA that imitates the
TikTok web viewer (grid -> modal viewer with pushState -> share menu). Proves the script's
logic (verify-after-click, skip, stop on blocker/uncertain); NOT the real tiktok.com markup."""
from pathlib import Path

import pytest

SCRIPT = (Path(__file__).resolve().parent.parent / "assets" / "browser_script.js").read_text(encoding="utf-8")


def _chromium_ok() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _chromium_ok(), reason="Chromium not available")

PAGE = """<!doctype html><html><body>
<button data-e2e="edit-profile-entrance">Edit profile</button>
<p role="tab" data-e2e="repost-tab" aria-selected="false">Reposts</p>
<div data-e2e="user-repost-item-list" id="grid"></div><div id="viewer"></div>
<script>
const MODE = "%(mode)s"; const IDS = %(ids)s; const reposted = {}; IDS.forEach(i => reposted[i] = true);
window.clicks = []; const grid = document.getElementById('grid'), viewer = document.getElementById('viewer');
function drawGrid(){ grid.innerHTML=''; IDS.filter(i=>reposted[i]).forEach(id=>{ const w=document.createElement('div');
  w.setAttribute('data-e2e','user-repost-item'); w.style.height='60px';
  w.innerHTML='<a href="/@creator/video/'+id+'">v'+id+'</a>'; w.firstChild.onclick=e=>{e.preventDefault();openV(id)}; grid.appendChild(w);}); }
document.querySelector('[data-e2e="repost-tab"]').onclick=function(){this.setAttribute('aria-selected','true');drawGrid();};
function openV(id){ history.pushState({}, '', '/@creator/video/'+id);
  viewer.innerHTML='<div role="dialog"><button data-e2e="browse-close">x</button><button data-e2e="share-icon">Share</button><div id="menu"></div></div>';
  viewer.querySelector('[data-e2e="browse-close"]').onclick=()=>{history.back();};
  viewer.querySelector('[data-e2e="share-icon"]').onclick=()=>{ if (MODE==='unreadable') return;
    const m=document.getElementById('menu'); const on=reposted[id];
    m.innerHTML='<div role="button" data-e2e="share-repost" aria-label="'+(on?'Remove repost':'Repost')+'">'+(on?'Remove repost':'Repost')+'</div>';
    m.firstChild.onclick=()=>{ if(!on) return; window.clicks.push(id); if (MODE==='noop') return; reposted[id]=false;
      m.innerHTML='<div role="button" data-e2e="share-repost" aria-label="Repost">Repost</div>'; };};
}
window.addEventListener('popstate',()=>{ if(!location.pathname.includes('/video/')) { viewer.innerHTML=''; drawGrid(); } });
%(extra)s
</script></body></html>"""


def run(mode="ok", n=3, extra="", url="/@me", maxwait=60):
    from playwright.sync_api import sync_playwright

    ids = [str(7000000000000000000 + i) for i in range(n)]
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.route("**/*", lambda r: r.fulfill(body=PAGE % dict(mode=mode, ids=ids, extra=extra), content_type="text/html"))
        pg.goto("http://example.test" + url)
        pg.on("dialog", lambda d: d.accept())
        pg.evaluate("document.querySelector('[data-e2e=repost-tab]').click()")
        pg.evaluate(SCRIPT.replace("delayMin: 3000, delayMax: 6000", "delayMin: 50, delayMax: 100").replace("waitMs: 8000", "waitMs: 2000"))
        pg.click("#rc-go")
        pg.wait_for_function("() => /Selesai|Dihentikan|BERHENTI|Buka halaman|Dibatalkan/.test(document.querySelector('#rc-log').innerText)", timeout=maxwait * 1000)
        pg.wait_for_timeout(300)
        out = dict(state=pg.evaluate("(({removed,skipped,failed,uncertain})=>({removed,skipped,failed,uncertain}))(window.__repostCleaner.state)"),
                   clicks=pg.evaluate("window.clicks"), log=pg.inner_text("#rc-log"))
        b.close()
    return out


def test_removes_all_with_verification():
    r = run("ok", n=3)
    assert r["state"]["removed"] == 3 and r["state"]["failed"] == 0
    assert len(r["clicks"]) == 3


def test_noop_click_is_failed_not_retried_and_stops_after_two():
    r = run("noop", n=5)
    assert r["state"]["removed"] == 0 and r["state"]["failed"] == 2     # stops after 2 failures in a row
    assert len(r["clicks"]) == 2                                        # never clicked twice on one item
    assert "BERHENTI" in r["log"]


def test_unreadable_menu_clicks_nothing():
    r = run("unreadable", n=3)
    assert r["clicks"] == [] and r["state"]["removed"] == 0


def test_blocker_text_stops_run():
    extra = "setTimeout(()=>{const d=document.createElement('div');d.setAttribute('role','dialog');d.textContent='Maximum number of attempts reached. Try again later.';document.body.appendChild(d);},0);"
    r = run("ok", n=3, extra=extra)
    assert r["clicks"] == [] and "BERHENTI" in r["log"]


def test_refuses_when_not_on_profile_page():
    r = run("ok", n=2, url="/foryou")
    assert r["clicks"] == []
