"""Repost Cleaner entry point.

    python main.py              # start the app
    python main.py --smoke      # build the window, process events, exit (CI check)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _resource(*parts: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))  # PyInstaller-aware
    return base.joinpath(*parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Repost Cleaner")
    parser.add_argument("--smoke", action="store_true", help="start, render once, and exit")
    parser.add_argument("--data-dir", help="override the data folder (default: %%APPDATA%%/RepostCleaner)")
    args = parser.parse_args(argv)

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from config.settings import APP_NAME, get_paths
    from core.app_service import AppService
    from gui.main_window import MainWindow
    from gui.theme import apply_theme
    from utils.logger import setup_logging

    paths = get_paths(Path(args.data_dir) if args.data_dir else None)
    setup_logging(paths.logs_dir)

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    icon = _resource("assets", "icon.ico")
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))

    service = AppService(paths)
    apply_theme(app, service.settings.theme)
    if args.smoke:
        service.settings.auto_check_updates = False
    window = MainWindow(service)
    window.show()
    if args.smoke:
        QTimer.singleShot(600, window.close)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
