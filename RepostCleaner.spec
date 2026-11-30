# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Repost Cleaner (one-folder build -> dist/RepostCleaner/RepostCleaner.exe).
#
# One-folder is deliberate: Playwright ships a Node.js driver that must live on disk,
# and one-file builds re-extract everything on every start and trigger more antivirus
# false positives. The browser itself is NOT bundled: the app drives the Microsoft Edge /
# Google Chrome that is already installed on the machine.
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [], [], []
for package in ("playwright",):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

datas += [("assets/icon.ico", "assets"), ("assets/icon.png", "assets"), ("assets/browser_script.js", "assets")]

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + ["playwright.async_api"],
    excludes=["tkinter", "pytest", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtQuick"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RepostCleaner",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon="assets/icon.ico",
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="RepostCleaner")
