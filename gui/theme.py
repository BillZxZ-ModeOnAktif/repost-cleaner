"""Dark / light themes as a single Qt stylesheet generated from a palette."""
from __future__ import annotations

from typing import Dict

from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QApplication

PALETTES: Dict[str, Dict[str, str]] = {
    "dark": dict(
        bg="#0d0f14", surface="#12151c", card="#181c26", border="#252a38", text="#e8eaf0", muted="#8b93a7",
        accent="#6d8dff", accent_hover="#869fff", accent_text="#0a0c12", hover="#1f2432", selection="#27315a",
        success="#3ecf8e", danger="#ff5d6c", warning="#f5a524", input="#10131a",
    ),
    "light": dict(
        bg="#f4f5f9", surface="#ffffff", card="#ffffff", border="#dcdfe8", text="#1a1d27", muted="#667085",
        accent="#4a6bff", accent_hover="#3556e6", accent_text="#ffffff", hover="#eef0f7", selection="#dfe6ff",
        success="#16a36a", danger="#e5384b", warning="#c77a00", input="#f8f9fc",
    ),
}

_TEMPLATE = """
* { font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif; font-size: 13px; }
QWidget { background: @bg@; color: @text@; }
QWidget#Content, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget { background: @bg@; }
QLabel { background: transparent; }
QLabel[role="muted"] { color: @muted@; }
QLabel[role="title"] { font-size: 22px; font-weight: 600; }
QLabel[role="section"] { font-size: 14px; font-weight: 600; }
QLabel[role="value"] { font-size: 30px; font-weight: 700; }
QLabel[role="small"] { color: @muted@; font-size: 12px; }

QFrame#Sidebar { background: @surface@; border-right: 1px solid @border@; }
QFrame#Sidebar QLabel#Brand { font-size: 16px; font-weight: 700; padding: 0; }
QPushButton#NavButton {
    background: transparent; color: @muted@; border: none; border-radius: 8px;
    text-align: left; padding: 10px 14px; font-size: 13px;
}
QPushButton#NavButton:hover { background: @hover@; color: @text@; }
QPushButton#NavButton:checked { background: @selection@; color: @text@; font-weight: 600; }

QFrame#Card { background: @card@; border: 1px solid @border@; border-radius: 12px; }
QFrame#Card QLabel, QFrame#Card QCheckBox { background: transparent; }
QFrame#Banner { background: @warning@; border-radius: 10px; }
QFrame#Banner QLabel { color: #1a1204; background: transparent; font-weight: 600; }
QFrame#Banner QPushButton { background: #1a1204; color: #ffffff; border: none; }

QLabel#Pill { border-radius: 10px; padding: 3px 10px; font-size: 12px; font-weight: 600; background: @hover@; color: @muted@; }
QLabel#Pill[tone="ok"] { background: rgba(62,207,142,0.16); color: @success@; }
QLabel#Pill[tone="warn"] { background: rgba(245,165,36,0.18); color: @warning@; }
QLabel#Pill[tone="bad"] { background: rgba(255,93,108,0.16); color: @danger@; }
QLabel#Pill[tone="busy"] { background: rgba(109,141,255,0.18); color: @accent@; }

QPushButton {
    background: @hover@; color: @text@; border: 1px solid @border@; border-radius: 8px; padding: 8px 14px;
}
QPushButton:hover { border-color: @accent@; }
QPushButton:disabled { color: @muted@; background: @surface@; border-color: @border@; }
QPushButton[variant="primary"] { background: @accent@; color: @accent_text@; border: none; font-weight: 600; }
QPushButton[variant="primary"]:hover { background: @accent_hover@; }
QPushButton[variant="primary"]:disabled { background: @border@; color: @muted@; }
QPushButton[variant="danger"] { background: transparent; color: @danger@; border: 1px solid @danger@; }
QPushButton[variant="danger"]:hover { background: rgba(255,93,108,0.14); }
QPushButton[variant="danger"]:disabled { color: @muted@; border-color: @border@; }
QPushButton[variant="ghost"] { background: transparent; border: 1px solid transparent; color: @muted@; }
QPushButton[variant="ghost"]:hover { color: @text@; background: @hover@; }

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {
    background: @input@; border: 1px solid @border@; border-radius: 8px; padding: 6px 10px;
    selection-background-color: @selection@; selection-color: @text@;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: @accent@; }
QComboBox::drop-down { border: none; width: 22px; }
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {
    width: 18px; border: none; background: @hover@; subcontrol-origin: border;
}
QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-position: top right; border-top-right-radius: 7px; }
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-position: bottom right; border-bottom-right-radius: 7px; }
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover { background: @selection@; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { width: 0; height: 0; border-left: 4px solid transparent; border-right: 4px solid transparent; border-bottom: 5px solid @muted@; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { width: 0; height: 0; border-left: 4px solid transparent; border-right: 4px solid transparent; border-top: 5px solid @muted@; }
QComboBox QAbstractItemView { background: @card@; border: 1px solid @border@; selection-background-color: @selection@; outline: none; }
QPlainTextEdit { font-family: "Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace; font-size: 12px; }

QProgressBar { background: @input@; border: 1px solid @border@; border-radius: 7px; height: 14px; text-align: center; color: @text@; font-size: 11px; }
QProgressBar::chunk { background: @accent@; border-radius: 6px; }

QTableView, QTableWidget {
    background: @card@; alternate-background-color: @surface@; border: 1px solid @border@; border-radius: 10px;
    gridline-color: transparent; selection-background-color: @selection@; selection-color: @text@; outline: none;
}
QTableView::item { padding: 4px 8px; border: none; }
QHeaderView::section { background: @surface@; color: @muted@; border: none; border-bottom: 1px solid @border@; padding: 8px; font-weight: 600; }
QTableView::indicator, QCheckBox::indicator {
    width: 16px; height: 16px; border: 1px solid @muted@; border-radius: 4px; background: @input@;
}
QTableView::indicator:checked, QCheckBox::indicator:checked { background: @accent@; border-color: @accent@; }
QTableView::indicator:disabled { border-color: @border@; background: @surface@; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: @border@; border-radius: 4px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: @muted@; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: @border@; border-radius: 4px; min-width: 28px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QGroupBox { border: 1px solid @border@; border-radius: 10px; margin-top: 14px; padding: 16px 12px 12px 12px; background: @card@; }
QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 6px; color: @muted@; font-weight: 600; background: @bg@; }
QToolTip { background: @card@; color: @text@; border: 1px solid @border@; padding: 4px 8px; }
QDialog, QMessageBox { background: @surface@; }
"""


def build_stylesheet(theme: str) -> str:
    palette = PALETTES.get(theme, PALETTES["dark"])
    css = _TEMPLATE
    for key, value in palette.items():
        css = css.replace(f"@{key}@", value)
    return css


def apply_theme(app: QApplication, theme: str) -> None:
    app.setStyle("Fusion")
    font = QFont()
    font.setPointSizeF(9.5)
    app.setFont(font)
    app.setStyleSheet(build_stylesheet(theme))


def color(theme: str, key: str) -> QColor:
    return QColor(PALETTES.get(theme, PALETTES["dark"])[key])
