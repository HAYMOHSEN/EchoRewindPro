"""Design tokens, fonts and the application style sheet (light and dark)."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPalette

from ..paths import resources_dir

log = logging.getLogger(__name__)

FONT_FAMILY = "IBM Plex Sans Arabic"
_font_loaded = False


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    sidebar: str
    surface: str
    surface2: str
    surface3: str
    border: str
    border_strong: str
    text: str
    text2: str
    text3: str
    accent: str
    accent_hover: str
    accent_text: str
    accent_soft: str
    amber: str
    amber_soft: str
    danger: str
    danger_soft: str
    success: str
    warning: str
    wave: str
    wave_dim: str
    shadow: str


DARK = Palette(
    name="dark",
    bg="#0E131B", sidebar="#0B1017", surface="#151C27", surface2="#1B2431", surface3="#232E3E",
    border="#263142", border_strong="#34425A",
    text="#E9EEF5", text2="#A3AFC0", text3="#738097",
    accent="#33D6C0", accent_hover="#5BE2CF", accent_text="#05211D", accent_soft="rgba(51,214,192,0.14)",
    amber="#F6B847", amber_soft="rgba(246,184,71,0.18)",
    danger="#F2707A", danger_soft="rgba(242,112,122,0.14)", success="#45D48A", warning="#F6B847",
    wave="#7F8DA3", wave_dim="#3A475B", shadow="rgba(0,0,0,0.55)",
)

LIGHT = Palette(
    name="light",
    bg="#F3F5F9", sidebar="#EAEEF4", surface="#FFFFFF", surface2="#F5F7FA", surface3="#EBEFF5",
    border="#DCE2EB", border_strong="#C6CFDC",
    text="#111827", text2="#4B5668", text3="#7A8597",
    accent="#0E8F80", accent_hover="#0B7A6D", accent_text="#FFFFFF", accent_soft="rgba(14,143,128,0.11)",
    amber="#D98A12", amber_soft="rgba(217,138,18,0.16)",
    danger="#C93A47", danger_soft="rgba(201,58,71,0.10)", success="#16924F", warning="#B9740B",
    wave="#8792A6", wave_dim="#CDD4DF", shadow="rgba(15,23,42,0.18)",
)

_current = DARK


def current() -> Palette:
    return _current


def load_fonts() -> str:
    """Register the bundled typeface (Latin + Arabic). Returns the family name to use."""
    global _font_loaded
    if _font_loaded:
        return FONT_FAMILY
    fonts = resources_dir() / "fonts"
    families: set[str] = set()
    for f in sorted(fonts.glob("*.ttf")):
        fid = QFontDatabase.addApplicationFont(str(f))
        if fid >= 0:
            families.update(QFontDatabase.applicationFontFamilies(fid))
        else:
            log.warning("Font failed to load: %s", f.name)
    _font_loaded = True
    if FONT_FAMILY not in families:
        log.warning("Bundled font unavailable; using the system font")
    return FONT_FAMILY


def system_prefers_dark() -> bool:
    try:
        hints = QGuiApplication.styleHints()
        return hints.colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return False


def resolve(theme_setting: str) -> Palette:
    if theme_setting == "light":
        return LIGHT
    if theme_setting == "dark":
        return DARK
    return DARK if system_prefers_dark() else LIGHT


def apply(app, theme_setting: str) -> Palette:
    """Apply palette + style sheet to the whole application."""
    global _current
    pal = resolve(theme_setting)
    _current = pal
    family = load_fonts()
    font = QFont(family)
    font.setPointSizeF(10.0)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    font.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)
    app.setFont(font)

    qp = QPalette()
    roles = {
        QPalette.ColorRole.Window: pal.bg, QPalette.ColorRole.WindowText: pal.text,
        QPalette.ColorRole.Base: pal.surface, QPalette.ColorRole.AlternateBase: pal.surface2,
        QPalette.ColorRole.Text: pal.text, QPalette.ColorRole.Button: pal.surface2,
        QPalette.ColorRole.ButtonText: pal.text, QPalette.ColorRole.Highlight: pal.accent,
        QPalette.ColorRole.HighlightedText: pal.accent_text, QPalette.ColorRole.ToolTipBase: pal.surface3,
        QPalette.ColorRole.ToolTipText: pal.text, QPalette.ColorRole.PlaceholderText: pal.text3,
        QPalette.ColorRole.Link: pal.accent,
    }
    for role, color in roles.items():
        qp.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        qp.setColor(QPalette.ColorGroup.Disabled, role, QColor(pal.text3))
    app.setPalette(qp)
    app.setStyleSheet(stylesheet(pal, family))
    return pal


def _ui_asset(name: str) -> str:
    return (resources_dir() / "ui" / name).as_posix()


def stylesheet(p: Palette, family: str) -> str:
    return f"""
* {{ font-family: "{family}", "Segoe UI", sans-serif; }}
QWidget {{ color: {p.text}; font-size: 14px; }}
QMainWindow, QDialog#Onboarding, QWidget#Page {{ background: {p.bg}; }}
QToolTip {{ background: {p.surface3}; color: {p.text}; border: 1px solid {p.border_strong}; padding: 6px 8px; border-radius: 6px; }}

/* ---------- sidebar ---------- */
QFrame#Sidebar {{ background: {p.sidebar}; border: none; }}
QLabel#Brand {{ font-size: 16px; font-weight: 600; }}
QLabel#BrandSub {{ color: {p.text3}; font-size: 12px; }}
QPushButton#Nav {{ text-align: left; padding: 10px 14px; border: none; border-radius: 9px; background: transparent;
                   color: {p.text2}; font-size: 14px; font-weight: 500; }}
QPushButton#Nav:hover {{ background: {p.surface2}; color: {p.text}; }}
QPushButton#Nav:checked {{ background: {p.accent_soft}; color: {p.text}; font-weight: 600; }}
QPushButton#Nav:focus {{ outline: none; border: 2px solid {p.accent}; }}
QFrame#StatusCard {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 12px; }}

/* ---------- typography ---------- */
QLabel#H1 {{ font-size: 26px; font-weight: 600; }}
QLabel#H2 {{ font-size: 18px; font-weight: 600; }}
QLabel#H3 {{ font-size: 15px; font-weight: 600; }}
QLabel#Muted {{ color: {p.text2}; }}
QLabel#Caption {{ color: {p.text3}; font-size: 12px; }}
QLabel#Stat {{ font-size: 20px; font-weight: 600; }}
QLabel#Mono {{ font-family: "Cascadia Mono", "Consolas", monospace; color: {p.text2}; font-size: 13px; }}
QLabel#Kbd {{ background: {p.surface3}; border: 1px solid {p.border_strong}; border-bottom-width: 2px; border-radius: 6px;
              padding: 1px 7px; color: {p.text}; font-size: 12px; font-weight: 600; }}
QLabel#Pill {{ background: {p.surface3}; border-radius: 10px; padding: 2px 9px; color: {p.text2}; font-size: 12px; }}
QLabel#PillAccent {{ background: {p.accent_soft}; border-radius: 10px; padding: 2px 9px; color: {p.accent}; font-size: 12px; font-weight: 600; }}
QLabel#PillAmber {{ background: {p.amber_soft}; border-radius: 10px; padding: 2px 9px; color: {p.amber}; font-size: 12px; font-weight: 600; }}
QLabel#Error {{ color: {p.danger}; font-size: 12px; }}
QLabel#Ok {{ color: {p.success}; font-size: 12px; }}
QLabel#Link {{ color: {p.accent}; }}

/* ---------- cards ---------- */
QFrame#Card {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 14px; }}
QFrame#CardFlat {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 12px; }}
QFrame#Hud {{ background: {p.surface}; border: 1px solid {p.border_strong}; border-radius: 18px; }}
QFrame#Divider {{ background: {p.border}; max-height: 1px; min-height: 1px; border: none; }}
QFrame#Notice {{ background: {p.amber_soft}; border-radius: 10px; }}
QFrame#NoticeInfo {{ background: {p.accent_soft}; border-radius: 10px; }}
QFrame#Overlay {{ background: {p.surface}; border: 1px solid {p.border_strong}; border-radius: 16px; }}
QFrame#Toast {{ background: {p.surface3}; border: 1px solid {p.border_strong}; border-radius: 12px; }}

/* ---------- buttons ---------- */
QPushButton, QToolButton {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 9px;
                            padding: 8px 14px; color: {p.text}; font-weight: 500; }}
QPushButton:hover, QToolButton:hover {{ background: {p.surface3}; border-color: {p.border_strong}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {p.border}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {p.text3}; background: {p.surface2}; border-color: {p.border}; }}
QPushButton:focus, QToolButton:focus {{ border: 2px solid {p.accent}; }}
QPushButton#Primary {{ background: {p.accent}; color: {p.accent_text}; border: 1px solid {p.accent}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {p.accent_hover}; border-color: {p.accent_hover}; }}
QPushButton#Primary:disabled {{ background: {p.surface3}; color: {p.text3}; border-color: {p.border}; }}
QPushButton#Hero {{ background: {p.accent}; color: {p.accent_text}; border: none; border-radius: 12px;
                    padding: 14px 22px; font-size: 16px; font-weight: 600; }}
QPushButton#Hero:hover {{ background: {p.accent_hover}; }}
QPushButton#Ghost, QToolButton#Ghost {{ background: transparent; border: 1px solid transparent; }}
QToolButton#Ghost {{ padding: 4px; border-radius: 8px; }}
QPushButton#Ghost:hover, QToolButton#Ghost:hover {{ background: {p.surface2}; border-color: {p.border}; }}
QPushButton#Danger {{ background: transparent; color: {p.danger}; border: 1px solid {p.danger}; }}
QPushButton#Danger:hover {{ background: {p.danger_soft}; }}
QPushButton#Chip {{ padding: 5px 12px; border-radius: 15px; font-size: 13px; }}
QPushButton#Chip:checked {{ background: {p.amber_soft}; border-color: {p.amber}; color: {p.text}; font-weight: 600; }}
QPushButton#Seg {{ padding: 6px 10px; border-radius: 0px; font-size: 13px; min-width: 44px; }}
QPushButton#Seg:checked {{ background: {p.accent_soft}; border-color: {p.accent}; color: {p.text}; font-weight: 600; }}
QPushButton#Round {{ border-radius: 22px; min-width: 44px; max-width: 44px; min-height: 44px; max-height: 44px; padding: 0;
                     background: {p.accent}; border: none; }}
QPushButton#Round:hover {{ background: {p.accent_hover}; }}
QPushButton#Round:disabled {{ background: {p.surface3}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}

/* ---------- inputs ---------- */
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QKeySequenceEdit QLineEdit, QSpinBox {{
    background: {p.surface2}; border: 1px solid {p.border}; border-radius: 9px; padding: 7px 10px;
    selection-background-color: {p.accent}; selection-color: {p.accent_text}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{ border: 1px solid {p.accent}; }}
QLineEdit#Search {{ padding-left: 12px; border-radius: 10px; }}
QLineEdit#TitleEdit {{ font-size: 18px; font-weight: 600; background: transparent; border: 1px solid transparent; padding: 4px 6px; }}
QLineEdit#TitleEdit:hover {{ border-color: {p.border}; }}
QLineEdit#TitleEdit:focus {{ border-color: {p.accent}; background: {p.surface2}; }}
QComboBox {{ padding-right: 26px; min-height: 20px; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{_ui_asset('chevron-' + p.name + '.svg')}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {p.surface}; border: 1px solid {p.border_strong}; border-radius: 8px; padding: 4px;
                                selection-background-color: {p.accent_soft}; selection-color: {p.text}; outline: none; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {p.border_strong}; background: {p.surface2}; }}
QCheckBox::indicator:checked {{ background: {p.accent}; border-color: {p.accent}; image: url("{_ui_asset('check-' + p.name + '.svg')}"); }}
QCheckBox:disabled {{ color: {p.text3}; }}
QProgressBar {{ background: {p.surface3}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; text-align: center; }}
QProgressBar::chunk {{ background: {p.accent}; border-radius: 3px; }}

/* ---------- lists & scroll ---------- */
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ border-radius: 10px; padding: 0; margin: 2px 0; }}
QListWidget::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
QListWidget::item:hover:!selected {{ background: {p.surface2}; }}
QListWidget#Recent::item, QListWidget#MomentList::item {{ padding: 9px 10px; }}
QListWidget#Recent, QListWidget#MomentList {{ font-size: 13px; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.border_strong}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {p.text3}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p.border_strong}; border-radius: 4px; min-width: 30px; }}
QMenu {{ background: {p.surface}; border: 1px solid {p.border_strong}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 18px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p.accent_soft}; }}
QMenu::item:disabled {{ color: {p.text3}; }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: 5px 8px; }}
QMessageBox {{ background: {p.surface}; }}
"""
