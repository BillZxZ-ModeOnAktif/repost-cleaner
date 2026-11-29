"""A tiny local imitation of the TikTok Web pages the driver needs.

It exists ONLY to exercise PlaywrightDriver against a real Chromium without
touching real TikTok. It proves the driver logic works against pages shaped like
the default selectors expect; it proves nothing about the real site's markup.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Set

GIF = "data:image/gif;base64,R0lGODlhAQABAAAAACw="
DECOY_IDS = ["1111111111111111111", "1111111111111111112"]   # the user's own videos tab


class State:
    def __init__(self, n: int = 14):
        self.logged_in = True
        self.hide_nav = False                  # layout the default selectors do not recognise
        self.has_repost_tab = True
        self.ids: List[str] = [str(8000000000000000000 + i) for i in range(n)]
        self.reposted: Dict[str, bool] = {i: True for i in self.ids}
        self.noop_remove: Set[str] = set()     # server accepts the click but changes nothing
        self.removed_calls: List[str] = []


PROFILE = """<!doctype html><html><body style="margin:0">
<nav>%(nav)s</nav>
<button data-e2e="edit-profile-btn">Edit profile</button>
<div><p role="tab" data-e2e="videos-tab" aria-selected="true">Videos</p>%(tab)s</div>
<div id="list" data-e2e="user-post-item-list"></div>
<script>
const REPOSTS = %(reposts)s, OWN = %(own)s; let shown = 0, active = false;
const list = document.getElementById('list');
function add(id, who){ const a = document.createElement('a'); a.href = '/@'+who+'/video/'+id;
  a.style.cssText='display:block;height:340px;border-bottom:1px solid #ccc';
  a.innerHTML = '<img src="%(gif)s" alt="Title '+id+'" width="40" height="40">'; list.appendChild(a); }
OWN.forEach(id => add(id, 'me'));
function more(){ for (let i = 0; i < 4 && shown < REPOSTS.length; i++, shown++) add(REPOSTS[shown], 'creator'); }
const tab = document.querySelector('[data-e2e="repost-tab"]');
if (tab) tab.onclick = () => { tab.setAttribute('aria-selected','true'); active = true; list.innerHTML=''; more(); };
window.addEventListener('scroll', () => { if (active && innerHeight + scrollY > document.body.scrollHeight - 500) more(); });
</script></body></html>"""

VIDEO = """<!doctype html><html><body>
<nav>%(nav)s</nav>
<button data-e2e="share-icon" onclick="openMenu()">Share</button><div id="menu" style="display:none"></div>
<script>
const ID = "%(id)s"; const reposted = %(reposted)s; const menu = document.getElementById('menu');
function openMenu(){ menu.innerHTML = reposted && !window.__gone
   ? '<div data-e2e="remove-repost" onclick="rm()" style="cursor:pointer">Remove repost</div>'
   : '<div data-e2e="repost-option">Repost</div>'; menu.style.display = 'block'; }
async function rm(){ await fetch('/remove/' + ID, {method: 'POST'}); window.__gone = true; openMenu(); }
</script></body></html>"""

BLOCK_RATE = """<!doctype html><html><body><div role="dialog">Too many attempts. Please try again later.</div></body></html>"""
BLOCK_CAPTCHA = """<!doctype html><html><body><div id="captcha-verify-container" style="width:100px;height:100px">Verify</div></body></html>"""


class FakeTikTok:
    def __init__(self, n: int = 14):
        self.state = State(n)
        state = self.state

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # silence
                pass

            def _send(self, body: str, code: int = 200):
                data = body.encode()
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                if state.logged_in:
                    self.send_header("Set-Cookie", "sessionid=fake; Path=/")
                self.end_headers()
                self.wfile.write(data)

            def _nav(self) -> str:
                if state.hide_nav:
                    return ""
                if state.logged_in:
                    return '<a data-e2e="nav-profile" href="/@me">Profile</a>'
                return '<button data-e2e="top-login-button">Log in</button>'

            def do_GET(self):
                path = self.path.split("?")[0]
                if path in ("/", ""):
                    self._send(f"<html><body><nav>{self._nav()}</nav></body></html>")
                elif path == "/@me":
                    tab = '<p role="tab" data-e2e="repost-tab" aria-selected="false">Reposts</p>' if state.has_repost_tab else ""
                    live = [i for i in state.ids if state.reposted[i]]
                    self._send(PROFILE % dict(nav=self._nav(), tab=tab, reposts=json.dumps(live), own=json.dumps(DECOY_IDS), gif=GIF))
                elif path == "/blocked/rate":
                    self._send(BLOCK_RATE)
                elif path == "/blocked/captcha":
                    self._send(BLOCK_CAPTCHA)
                elif path.startswith("/@") and "/video/" in path:
                    vid = path.rsplit("/", 1)[-1]
                    self._send(VIDEO % dict(nav=self._nav(), id=vid, reposted=json.dumps(bool(state.reposted.get(vid, False)))))
                else:
                    self._send("not found", 404)

            def do_POST(self):
                if self.path.startswith("/remove/"):
                    vid = self.path.rsplit("/", 1)[-1]
                    state.removed_calls.append(vid)
                    if vid not in state.noop_remove:
                        state.reposted[vid] = False
                    self._send("ok")
                else:
                    self._send("no", 404)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}/"
        self._t = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self) -> "FakeTikTok":
        self._t.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
