/* Repost Cleaner - script browser biasa (jalan di tab TikTok Anda sendiri).
 * - Tidak mengirim data apa pun keluar, tidak membaca cookie/password.
 * - Hanya menekan tombol "Remove repost" yang terlihat di halaman.
 * - Berhenti sendiri bila ada captcha / pembatasan / elemen tidak dikenali.
 * Dipakai: buka profil Anda -> tab Reposts -> tempel script ini di Console -> tekan Mulai.
 */
(() => {
  if (window.__repostCleaner && window.__repostCleaner.destroy) window.__repostCleaner.destroy();

  const CFG = { delayMin: 3000, delayMax: 6000, maxItems: 100, maxFails: 2, waitMs: 8000 };
  const SEL = {
    tab: '[data-e2e="repost-tab"]',
    items: '[data-e2e="user-repost-item"] a[href*="/video/"], [data-e2e="user-repost-item-list"] a[href*="/video/"]',
    share: '[data-e2e="share-icon"], [data-e2e="browse-share-icon"], button[data-e2e="share-btn"]',
    close: '[data-e2e="browse-close"]',
    edit: '[data-e2e="edit-profile-entrance"], [data-e2e="edit-profile-btn"], [data-e2e="edit-profile"]',
    captcha: '#captcha-verify-container, .captcha_verify_container, [class*="captcha" i], [id*="captcha" i]',
  };
  const REMOVE_RE = /\b(remove|undo|delete)\s+repost\b|hapus\s+(postingan\s+ulang|repost)/i;
  const REPOST_RE = /^\s*(repost|posting\s*ulang)\s*$/i;
  const BLOCK_RE = /too many|try again later|maximum number|verify to continue|unusual activity|terlalu banyak|coba lagi nanti/i;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const rnd = (a, b) => a + Math.random() * (b - a);
  const visible = (el) => !!el && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
  const q = (s) => Array.from(document.querySelectorAll(s)).filter(visible);
  const label = (el) => (el.getAttribute('aria-label') || el.getAttribute('title') || el.innerText || '').trim();
  const vid = (href) => (String(href).match(/\/video\/(\d{6,})/) || [])[1] || '';

  const S = { running: false, stop: false, done: new Set(), removed: 0, skipped: 0, failed: 0, uncertain: 0, fails: 0 };
  let panel, logEl, statEl;

  function ui() {
    panel = document.createElement('div');
    panel.id = 'repost-cleaner-panel';
    panel.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:2147483647;width:300px;background:#14161a;color:#e8eaed;' +
      'font:13px/1.4 system-ui,sans-serif;border:1px solid #3a3f47;border-radius:10px;padding:12px;box-shadow:0 8px 30px #0008';
    panel.innerHTML = '<b>Repost Cleaner</b><div id="rc-stat" style="margin:6px 0">Siap.</div>' +
      '<div id="rc-log" style="height:110px;overflow:auto;font-size:11px;color:#9aa0a6;background:#0d0f12;border-radius:6px;padding:6px;margin-bottom:8px"></div>' +
      '<button id="rc-go" style="padding:6px 12px;border-radius:6px;border:0;background:#fe2c55;color:#fff;cursor:pointer">Mulai</button> ' +
      '<button id="rc-stop" style="padding:6px 12px;border-radius:6px;border:1px solid #555;background:none;color:#e8eaed;cursor:pointer">Stop</button> ' +
      '<button id="rc-x" style="float:right;padding:6px 8px;border:0;background:none;color:#9aa0a6;cursor:pointer">Tutup</button>';
    document.body.appendChild(panel);
    logEl = panel.querySelector('#rc-log');
    statEl = panel.querySelector('#rc-stat');
    panel.querySelector('#rc-go').onclick = start;
    panel.querySelector('#rc-stop').onclick = () => { S.stop = true; log('Stop diminta...'); };
    panel.querySelector('#rc-x').onclick = destroy;
  }
  function log(m) {
    if (!logEl) return;
    const d = document.createElement('div');
    d.textContent = new Date().toLocaleTimeString() + '  ' + m;
    logEl.appendChild(d);
    logEl.scrollTop = logEl.scrollHeight;
  }
  function stat() {
    statEl.textContent = `Dihapus ${S.removed} · dilewati ${S.skipped} · gagal ${S.failed} · tidak pasti ${S.uncertain}`;
  }
  function destroy() { S.stop = true; if (panel) panel.remove(); delete window.__repostCleaner; }

  function blocker() {
    if (q(SEL.captcha).length) return 'Captcha / verifikasi muncul';
    const dlg = q('[role="dialog"], [role="alertdialog"], [class*="toast" i]').map((e) => e.innerText || '').join(' ');
    return BLOCK_RE.test(dlg) ? 'TikTok menampilkan pembatasan: ' + dlg.slice(0, 80).replace(/\s+/g, ' ') : '';
  }

  // Cari kontrol Repost / Remove repost yang tampak. Mengembalikan {el, state} atau null.
  function control() {
    const cands = q('[data-e2e*="repost" i], [aria-label*="repost" i], button, [role="button"], [role="menuitem"], [role="option"]');
    let plain = null;
    for (const el of cands) {
      const t = label(el);
      if (!t || t.length > 40) continue;
      if (REMOVE_RE.test(t)) return { el, state: 'remove' };
      if (REPOST_RE.test(t) && !plain) plain = { el, state: 'repost' };
    }
    return plain;
  }

  async function waitFor(fn, ms) {
    const end = Date.now() + ms;
    while (Date.now() < end) { const v = fn(); if (v) return v; await sleep(150); }
    return null;
  }

  async function readState(withShare) {
    let c = control();
    if (c) return c;
    if (withShare) {
      const sh = q(SEL.share)[0];
      if (sh) { sh.click(); c = await waitFor(control, 4000); }
    }
    return c;
  }

  async function closeViewer() {
    const x = q(SEL.close)[0];
    if (x) x.click(); else history.back();
    await waitFor(() => q(SEL.items).length, 6000);
    await sleep(400);
  }

  function nextItem() {
    for (const a of q(SEL.items)) { const id = vid(a.href); if (id && !S.done.has(id)) return { a, id }; }
    return null;
  }

  async function handle({ a, id }) {
    S.done.add(id);
    a.click();
    const opened = await waitFor(() => location.pathname.includes('/video/' + id), CFG.waitMs);
    if (!opened) { S.uncertain++; log('Video ' + id + ': tidak terbuka, dilewati.'); return 'uncertain'; }
    await sleep(800);
    const b0 = blocker(); if (b0) throw new Error(b0);

    const c = await readState(true);
    if (!c) { S.uncertain++; log('Video ' + id + ': tombol Repost tidak ditemukan, dilewati (tidak disentuh).'); return 'uncertain'; }
    if (c.state === 'repost') { S.skipped++; log('Video ' + id + ': bukan repost Anda, dilewati.'); return 'skipped'; }

    c.el.click();
    await sleep(1500);
    const b1 = blocker(); if (b1) throw new Error(b1);
    const after = await readState(true);
    if (after && after.state === 'repost') { S.removed++; S.fails = 0; log('Video ' + id + ': repost dihapus (terverifikasi).'); return 'removed'; }
    S.failed++; S.fails++;
    log('Video ' + id + ': klik sudah dilakukan tapi hasil TIDAK terverifikasi. Tidak diulang.');
    return 'failed';
  }

  async function start() {
    if (S.running) return;
    if (!/\/@[^/]+\/?$/.test(location.pathname)) { log('Buka halaman profil Anda dulu (alamat berakhir dengan /@nama).'); return; }
    if (!q(SEL.edit).length && !/edit profile|ubah profil/i.test(document.body.innerText.slice(0, 5000))) {
      log('Tidak bisa memastikan ini profil ANDA sendiri (tombol Edit profile tidak terlihat). Dibatalkan.'); return;
    }
    const tab = q(SEL.tab)[0];
    if (!tab) { log('Tab Reposts tidak ditemukan. TikTok mungkin tidak menampilkannya di web / tampilan berubah.'); return; }
    if (!confirm('Hapus repost satu per satu dari tab Reposts Anda (maks ' + CFG.maxItems + ' per jalan)?\nAnda bisa menekan Stop kapan saja.')) return;

    S.running = true; S.stop = false; S.fails = 0;
    log('Mulai.');
    try {
      if (tab.getAttribute('aria-selected') !== 'true') { tab.click(); await sleep(1500); }
      let empty = 0;
      while (!S.stop && S.removed + S.failed + S.skipped + S.uncertain < CFG.maxItems) {
        const b = blocker(); if (b) throw new Error(b);
        const it = nextItem();
        if (!it) {
          if (++empty > 3) { log('Tidak ada item baru lagi. Selesai.'); break; }
          window.scrollBy(0, innerHeight); await sleep(1800); continue;
        }
        empty = 0;
        await handle(it);
        stat();
        if (S.fails >= CFG.maxFails) throw new Error('Gagal ' + S.fails + 'x berturut-turut. Tampilan TikTok mungkin berubah.');
        await closeViewer();
        await sleep(rnd(CFG.delayMin, CFG.delayMax));
      }
    } catch (e) {
      log('BERHENTI: ' + e.message + ' Lanjutkan secara manual / coba lagi nanti.');
    }
    S.running = false; stat();
    log(S.stop ? 'Dihentikan.' : 'Selesai.');
  }

  ui();
  window.__repostCleaner = { destroy, state: S };
  log('Panel siap. Pastikan tab Reposts terbuka, lalu tekan Mulai.');
})();
