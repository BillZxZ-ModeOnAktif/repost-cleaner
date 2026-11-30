# Repost Cleaner

Aplikasi desktop Windows (Python + PySide6 + Playwright) untuk membantu Anda menemukan dan menghapus **repost milik akun TikTok Anda sendiri** lewat TikTok Web — dengan konfirmasi, verifikasi, dan kontrol penuh di tangan Anda.

> ⚠️ **Baca dulu — status & batasan yang jujur**
>
> * Logika inti, GUI, dan driver browser **sudah diuji otomatis** (lihat bagian *Pengujian*), tetapi **tidak pernah diuji terhadap tiktok.com yang asli** dan tidak ada akun asli yang disentuh saat pengembangan.
> * Selector halaman TikTok di `config/selectors.py` adalah **tebakan terbaik** dan bisa tidak cocok dengan markup TikTok saat ini. Jalankan **Capability Check** dulu (read-only).
> * Sumber publik **saling bertentangan** soal apakah TikTok Web menampilkan tab *Reposts* dan tombol *Remove repost* untuk semua akun. Jika tidak tersedia di akun Anda, aplikasi akan menjelaskannya dan **tidak melakukan apa pun**; hapus lewat aplikasi mobile TikTok.
> * Mengotomatisasi situs web dapat melanggar Ketentuan Layanan TikTok. Anda menggunakan alat ini atas risiko sendiri.
> * `RepostCleaner.exe` **harus Anda build sendiri di Windows** (instruksi di bawah). Spec PyInstaller sudah divalidasi dengan build Linux, bukan build Windows.

## Cara kerja singkat

1. **Open Browser** → jendela Edge/Chrome terbuka. **Anda login sendiri** ke TikTok (aplikasi tidak pernah melihat password). Login cukup **sekali**; setelah itu tersimpan di profil aplikasi ini. Tips: login dengan QR code / nomor HP / email (login lewat Google sering ditolak di browser yang dikendalikan program). Login terdeteksi otomatis lewat keberadaan cookie sesi (hanya nama cookie yang dicek). Jika nama pengguna tidak terbaca, isi **TikTok username** di Settings.

> **Mode Cepat (v1.1):** di halaman *Scan Reposts* ada kartu "Quick mode". Aplikasi membuka TikTok di browser default Anda (yang sudah login) dan menyalin script ke clipboard; Anda menempelnya di Console (F12). Script hanya menekan tombol "Remove repost" yang terlihat, memverifikasi tiap hasil, dan berhenti sendiri saat captcha/pembatasan. Script diuji pada halaman tiruan, belum pada tiktok.com asli.

> **Update otomatis (v1.2):** saat dibuka, aplikasi mengecek versi baru di GitHub Releases (permintaan anonim, tidak ada data Anda yang dikirim). Jika ada, muncul tombol *Update now*; installer diunduh, diverifikasi SHA-256, lalu dipasang diam-diam dan aplikasi dibuka lagi. Repo harus tetap **Public** agar pengecekan ini berfungsi.

> Catatan: aplikasi tidak bisa memakai browser default Anda yang sudah login. Chrome/Edge 136+ memblokir kendali otomatis pada profil default, dan menyalin cookie dari profil asli melanggar aturan keamanan aplikasi ini.
2. **Check Login** → **Capability Check** (opsional, sangat disarankan) → **Start Scan** (hanya membaca).
3. Di **Repost Manager** pilih item → **Remove Selected…** → dialog konfirmasi → diproses **satu per satu** dengan jeda acak.
4. Setiap hasil **diverifikasi dari tampilan halaman** (halaman dibuka ulang dan menu Share dibaca). Klik saja tidak dianggap berhasil.

## Prasyarat

* Windows 10/11
* Python 3.12+ (centang *Add python.exe to PATH* saat instalasi)
* Microsoft Edge (bawaan Windows) atau Google Chrome. Tidak perlu mengunduh browser Playwright.

## Installer Windows (next → next → install)

Cara termudah, tanpa Python dan tanpa `pip` di komputer Anda — GitHub yang membuat `RepostCleaner-Setup-x.y.z.exe`:

1. Buat repositori GitHub baru (boleh *private*), lalu unggah seluruh isi folder ini. Pastikan folder `.github\workflows\build-installer.yml` ikut terunggah.
2. Buka tab **Actions → Build Windows installer → Run workflow**. Tunggu sekitar 5–10 menit.
3. Buka hasil run tersebut → bagian **Artifacts** → unduh **RepostCleaner-Setup** (zip berisi satu file `.exe`).
4. Jalankan `.exe` itu: pilih folder instalasi, Next, Install, Finish. Shortcut Start Menu/Desktop dan uninstaller dibuat otomatis.

Alternatif: buat *Release* dengan tag `v1.0.0` dan installer otomatis terlampir di halaman Release. Atau, jika Inno Setup sudah terpasang di Windows, jalankan `build_installer.bat`.

Catatan: installer tidak ditandatangani digital, jadi Windows SmartScreen dapat menampilkan "Windows protected your PC" → klik **More info → Run anyway**. Data pengguna (`%APPDATA%\RepostCleaner`) tidak dihapus saat uninstall.

## Menjalankan dari source (CMD)

```bat
cd repost-cleaner
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Atau klik dua kali `run.bat` (membuat venv otomatis saat pertama kali).

## Menjalankan tes otomatis

```bat
.venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest
```

Tes memakai **mock browser** (tanpa akun TikTok). Tes integrasi `test_integration_playwright.py` memakai Chromium sungguhan terhadap **server TikTok tiruan lokal** dan otomatis dilewati bila Chromium tidak tersedia. Untuk menjalankannya dengan browser Playwright: `python -m playwright install chromium`. Untuk melewatinya: `python -m pytest --ignore=tests/test_integration_playwright.py`.

## Build `RepostCleaner.exe`

```bat
build_exe.bat
```

Skrip ini membuat venv → install dependensi → menjalankan tes → PyInstaller. Hasil: **`dist\RepostCleaner\RepostCleaner.exe`** (mode *one-folder*; salin seluruh folder `RepostCleaner`). Mode one-folder dipilih sengaja karena driver Node milik Playwright harus ada di disk dan build one-file lebih sering memicu false-positive antivirus.

Perintah manual yang setara:

```bat
pip install -r requirements-dev.txt
pyinstaller RepostCleaner.spec --noconfirm --clean
```

## Lokasi data

`%APPDATA%\RepostCleaner\` (bisa diubah dengan `--data-dir` atau variabel `REPOST_CLEANER_HOME`)

| Item | Lokasi |
|---|---|
| Database (daftar repost, riwayat, pengaturan) | `repost_cleaner.db` |
| Sesi browser (login Anda, hanya di komputer ini) | `browser_profile\` |
| Log teknis | `logs\repost_cleaner.log` |
| Override selector (opsional) | `selectors.json` |

Database **tidak memiliki kolom untuk password/cookie/token** dan menolak menyimpan kunci pengaturan yang terlihat seperti kredensial.

## Jaminan keselamatan (masing-masing punya tes)

* Tidak ada penghapusan tanpa konfirmasi eksplisit (dialog + kotak centang; core menolak `confirmed=False`).
* Hanya kontrol **Remove repost** yang terlihat di halaman; tanpa API internal TikTok.
* Item hanya diproses jika URL tersimpan **dan** halaman yang terbuka memiliki ID video yang sama persis.
* Satu item per waktu, jeda acak yang dapat dikonfigurasi (ada batas minimum yang tidak bisa diturunkan).
* Hasil tidak jelas → status **Needs manual check**, **tidak pernah di-retry otomatis**. *Retry Failed* hanya untuk item **Failed** (klik tidak terjadi / terbukti belum berhasil).
* CAPTCHA, verifikasi, rate limit, checkpoint → otomatisasi **berhenti dan menunggu Anda** menyelesaikannya manual lalu menekan *Resume*. Tidak ada upaya melewatinya.
* Beberapa kegagalan beruntun → proses berhenti dan meminta Anda memeriksa manual (kemungkinan layout TikTok berubah).
* **Stop** aman: item yang sedang berjalan diselesaikan dan diverifikasi, sisanya tidak disentuh.
* Ekspor CSV menetralkan *formula injection* (judul video berasal dari web).

## Jika TikTok mengubah tampilan (selector tidak valid)

Aplikasi mendeteksi kegagalan, berhenti, dan menampilkan banner. Untuk memperbaikinya:

1. *Settings → Create Selector Override File* membuat `selectors.json` berisi nilai bawaan.
2. Edit selector yang gagal (daftar kandidat; yang pertama terlihat dipakai), simpan, restart aplikasi.
3. Jalankan **Capability Check** lagi. Hapus file itu untuk kembali ke nilai bawaan.

## Struktur proyek

```
repost-cleaner/
├── main.py                  # entry point (--smoke, --data-dir)
├── requirements.txt / requirements-dev.txt
├── RepostCleaner.spec, build_exe.bat, run.bat
├── config/    settings.py (path, Settings), selectors.py (selector & pola blocker)
├── core/
│   ├── models.py, errors.py, events.py
│   ├── driver.py            # kontrak PageDriver (dipakai scanner/remover & mock)
│   ├── browser_manager.py   # Playwright persistent context (Edge/Chrome)
│   ├── playwright_driver.py # implementasi PageDriver
│   ├── tiktok_scanner.py    # scan Reposts (read-only, anti-duplikat)
│   ├── repost_manager.py    # removal workflow + capability check
│   ├── task_controller.py   # start/pause/resume/stop kooperatif
│   ├── guard.py, async_runner.py, app_service.py
├── gui/       main_window, dashboard, scanner, repost_manager, history, settings, about, theme, widgets, bridge
├── database/  database.py
├── utils/     logger.py, helpers.py
├── assets/    icon.ico, icon.png
└── tests/     (mock browser, GUI offscreen, integrasi Playwright)
```

## Pengujian — apa yang benar-benar diverifikasi

Dijalankan di Linux dengan Python 3.13, PySide6 6.12, Playwright 1.63: **119 tes lulus**.

| Area | Cakupan |
|---|---|
| Inisialisasi browser | kanal Edge/Chrome/Chromium, mode terlihat, profil privat, gagal-luncur ramah, jendela ditutup pengguna, logout, clear session |
| Deteksi login | mock + Chromium sungguhan (termasuk DOM basi) |
| Scan | infinite scroll, halaman lambat vs akhir daftar, duplikat, URL tidak valid/host salah, tab tidak ada, batas item, rekonsiliasi, tab kosong tidak menghapus data |
| Removal | konfirmasi wajib, verifikasi, klik tanpa efek ≠ sukses, uncertain tidak di-retry, ID halaman berbeda, URL dimanipulasi, berhenti setelah kegagalan beruntun |
| Pause/Resume/Stop | controller, service, dan GUI |
| Blocker | CAPTCHA/rate limit menghentikan otomatisasi sampai *Resume* (mock + Chromium) |
| GUI | menu sidebar, counter dashboard, seleksi, filter, dialog konfirmasi, banner, pengaturan, riwayat, CSV, tema |
| Error handling | crash driver, belum login, browser tertutup, `selectors.json` rusak, kegagalan Playwright |

**Tidak diverifikasi:** markup asli tiktok.com, perilaku akun/region tertentu, build `.exe` di Windows, jendela GUI di layar Windows nyata (GUI diuji *offscreen*).

## Keterbatasan yang diketahui

* Scroll memakai window utama; jika TikTok memindahkan daftar ke container scroll internal, scan bisa berhenti lebih awal (aplikasi tetap melaporkan alasannya, dan Anda bisa scan ulang).
* Verifikasi akhir membaca menu Share di halaman video; jika TikTok mengubah teks "Repost"/"Remove repost" (selain Inggris dan Indonesia), tambahkan lewat `selectors.json`.
* Thumbnail diunduh anonim dari CDN TikTok; set `REPOST_CLEANER_NO_THUMBS=1` untuk mematikannya.
* "Logout" menghapus cookie lokal saja; sesi di server TikTok tidak dicabut (gunakan menu logout TikTok untuk itu).
