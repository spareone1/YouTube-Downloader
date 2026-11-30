"""앱 전체 디자인: 색 토큰(라이트/다크) + Qt 스타일시트.

Fusion 스타일을 바탕으로 깔아서 Windows·macOS·Linux에서 같은 모양이 나오게 한다.
시스템 다크 모드를 따르고, 실행 중에 바뀌어도 다시 적용한다.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import platformdirs

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette

from ytd import APP_NAME


@dataclass(frozen=True)
class Tokens:
    bg: str
    card: str
    border: str
    text: str
    muted: str
    hover: str
    input_bg: str
    track: str
    accent: str
    accent_hover: str
    accent_disabled: str
    on_accent: str
    selection: str
    success: str
    danger: str
    warning: str


LIGHT = Tokens(
    bg="#f3f4f7", card="#ffffff", border="#e3e5ea", text="#1d2129", muted="#6b7280", hover="#f1f2f5",
    input_bg="#fafbfc", track="#eceef2", accent="#4f46e5", accent_hover="#4338ca", accent_disabled="#c7c9f5",
    on_accent="#ffffff", selection="#eef0ff", success="#16a34a", danger="#dc2626", warning="#d97706",
)
DARK = Tokens(
    bg="#141518", card="#1d1f23", border="#2c2f36", text="#e8e9ec", muted="#9298a3", hover="#25282e",
    input_bg="#17181b", track="#2c2f36", accent="#6366f1", accent_hover="#7c7ff5", accent_disabled="#3a3c6b",
    on_accent="#ffffff", selection="#272a45", success="#22c55e", danger="#f05252", warning="#f59e0b",
)

_current: Tokens = LIGHT


def current() -> Tokens:
    return _current


def tint(color: str, alpha: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(alpha)
    return c


def _palette(t: Tokens) -> QPalette:
    p = QPalette()
    roles = {
        QPalette.ColorRole.Window: t.bg, QPalette.ColorRole.WindowText: t.text,
        QPalette.ColorRole.Base: t.card, QPalette.ColorRole.AlternateBase: t.hover,
        QPalette.ColorRole.Text: t.text, QPalette.ColorRole.Button: t.card,
        QPalette.ColorRole.ButtonText: t.text, QPalette.ColorRole.Highlight: t.accent,
        QPalette.ColorRole.HighlightedText: t.on_accent, QPalette.ColorRole.ToolTipBase: t.card,
        QPalette.ColorRole.ToolTipText: t.text, QPalette.ColorRole.PlaceholderText: t.muted,
        QPalette.ColorRole.Mid: t.border, QPalette.ColorRole.Midlight: t.border,
        QPalette.ColorRole.Dark: t.border, QPalette.ColorRole.Light: t.card,
        QPalette.ColorRole.Link: t.accent, QPalette.ColorRole.LinkVisited: t.accent,
    }
    for role, color in roles.items():
        p.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor(t.muted))
    return p


_ARROW_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" viewBox="0 0 10 10">'
    '<path d="M2 3.5 L5 6.5 L8 3.5" fill="none" stroke="{color}" stroke-width="1.6" '
    'stroke-linecap="round" stroke-linejoin="round"/></svg>'
)


def _icon_file(name: str, color: str) -> str:
    """스타일시트에서 쓸 작은 SVG 아이콘을 캐시 폴더에 만들고 경로를 돌려준다 (모든 OS에서 / 구분자)."""
    d = Path(platformdirs.user_cache_dir(APP_NAME, appauthor=False)) / "icons"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{name}-{color.lstrip('#')}.svg"
    if not f.exists():
        f.write_text(_ARROW_SVG.format(color=color), encoding="utf-8")
    return f.as_posix()


def stylesheet(t: Tokens) -> str:
    arrow = _icon_file("chevron", t.muted)
    arrow_disabled = _icon_file("chevron", t.border)
    return f"""
* {{ font-size: 13px; }}
QWidget {{ color: {t.text}; }}
QMainWindow, QWidget#root {{ background: {t.bg}; }}

QFrame#card {{ background: {t.card}; border: 1px solid {t.border}; border-radius: 12px; }}
QLabel#title {{ font-size: 21px; font-weight: 700; }}
QLabel[role="section"] {{ font-size: 14px; font-weight: 600; }}
QLabel[role="muted"] {{ color: {t.muted}; }}
QLabel[role="field"] {{ color: {t.muted}; font-size: 12px; }}
QLabel[role="badge"] {{ background: {t.track}; color: {t.muted}; border-radius: 9px; padding: 1px 8px;
                        font-size: 12px; font-weight: 600; }}

QPlainTextEdit, QLineEdit {{
    background: {t.input_bg}; border: 1px solid {t.border}; border-radius: 8px; padding: 6px 8px;
    selection-background-color: {t.accent}; selection-color: {t.on_accent};
}}
QPlainTextEdit:focus, QLineEdit:focus {{ border: 1px solid {t.accent}; }}

QComboBox {{
    background: {t.input_bg}; border: 1px solid {t.border}; border-radius: 8px;
    padding: 4px 10px; min-width: 64px; min-height: 22px;
}}
QComboBox:hover {{ border-color: {t.muted}; }}
QComboBox::drop-down {{ border: none; width: 24px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url("{arrow}"); width: 10px; height: 10px; }}
QComboBox::down-arrow:disabled {{ image: url("{arrow_disabled}"); }}
QComboBox:disabled {{ color: {t.muted}; }}
QComboBox QAbstractItemView {{
    background: {t.card}; border: 1px solid {t.border}; selection-background-color: {t.selection};
    selection-color: {t.text}; outline: 0; padding: 4px;
}}

QPushButton {{
    background: {t.card}; border: 1px solid {t.border}; border-radius: 8px; padding: 7px 14px;
}}
QPushButton:hover {{ background: {t.hover}; }}
QPushButton:disabled {{ color: {t.muted}; }}
QPushButton[kind="primary"] {{
    background: {t.accent}; color: {t.on_accent}; border: none; font-weight: 600; padding: 8px 18px;
}}
QPushButton[kind="primary"]:hover {{ background: {t.accent_hover}; }}
QPushButton[kind="primary"]:disabled {{ background: {t.accent_disabled}; color: {t.on_accent}; }}
QPushButton[kind="ghost"] {{ background: transparent; border: none; color: {t.muted}; padding: 6px 10px; }}
QPushButton[kind="ghost"]:hover {{ background: {t.hover}; color: {t.text}; }}
QPushButton[kind="ghost"]:disabled {{ color: {t.border}; }}

QFrame#segment {{ background: {t.track}; border-radius: 9px; }}
QPushButton[kind="segment"] {{
    background: transparent; border: none; border-radius: 7px; padding: 6px 20px;
    color: {t.muted}; font-weight: 600;
}}
QPushButton[kind="segment"]:hover {{ color: {t.text}; }}
QPushButton[kind="segment"]:checked {{ background: {t.card}; color: {t.text}; }}

QCheckBox {{ spacing: 6px; }}
QCheckBox:disabled {{ color: {t.muted}; }}

QTableView {{
    background: {t.card}; border: none; gridline-color: transparent; outline: 0;
    selection-background-color: {t.selection}; selection-color: {t.text};
}}
QTableView::item {{ border-bottom: 1px solid {t.border}; }}
QTableView::item:selected {{ background: {t.selection}; color: {t.text}; }}
QListWidget {{ background: {t.card}; border: 1px solid {t.border}; border-radius: 8px; padding: 4px; outline: 0; }}
QListWidget::item {{ padding: 5px 6px; border-radius: 5px; }}
QListWidget::item:hover {{ background: {t.hover}; }}
QListWidget::item:selected {{ background: {t.selection}; color: {t.text}; }}
QDialog {{ background: {t.bg}; }}
QHeaderView::section {{
    background: {t.card}; color: {t.muted}; border: none; border-bottom: 1px solid {t.border};
    padding: 6px 10px; font-size: 12px; font-weight: 600;
}}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t.border}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {t.muted}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QMenu {{ background: {t.card}; border: 1px solid {t.border}; border-radius: 8px; padding: 5px; }}
QMenu::item {{ padding: 6px 22px 6px 12px; border-radius: 5px; }}
QMenu::item:selected {{ background: {t.selection}; color: {t.text}; }}
QMenu::separator {{ height: 1px; background: {t.border}; margin: 4px 6px; }}
QToolTip {{ background: {t.card}; color: {t.text}; border: 1px solid {t.border}; padding: 6px; }}
QMessageBox {{ background: {t.card}; }}
"""


def is_dark(app: QGuiApplication) -> bool:
    return app.styleHints().colorScheme() == Qt.ColorScheme.Dark


def apply(app) -> None:
    global _current
    _current = DARK if is_dark(app) else LIGHT
    app.setStyle("Fusion")
    app.setPalette(_palette(_current))
    app.setStyleSheet(stylesheet(_current))


def install(app) -> None:
    """테마를 적용하고, 시스템 라이트/다크 전환을 따라간다."""
    apply(app)
    app.styleHints().colorSchemeChanged.connect(lambda *_: apply(app))
