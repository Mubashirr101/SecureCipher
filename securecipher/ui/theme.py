"""Colour palettes and the application-wide stylesheet.

One stylesheet, generated from a palette, is applied to the QApplication, so
every widget and dialog follows the theme without per-widget styling.
"""

from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from ..paths import resource_path

PALETTES = {
    "dark": {
        "bg": "#03202D", "sidebar": "#021821", "surface": "#062C3D", "surface2": "#0A3A50",
        "input": "#04212E", "border": "#16506A", "text": "#E9F1F4", "muted": "#8DB0BF",
        "accent": "#ECB365", "accent_hover": "#F3C585", "on_accent": "#04293A",
        "danger": "#E8705F", "success": "#5CC28C", "warning": "#ECB365", "selection": "#1D6585",
    },
    "light": {
        "bg": "#F5F2EB", "sidebar": "#04293A", "surface": "#FFFFFF", "surface2": "#F1EDE4",
        "input": "#FFFFFF", "border": "#DCD3C3", "text": "#10232C", "muted": "#5A6E77",
        "accent": "#064663", "accent_hover": "#0A5A7E", "on_accent": "#FFFFFF",
        "danger": "#C2412F", "success": "#1F8A53", "warning": "#A86A12", "selection": "#CFE3EC",
    },
}
# The sidebar is navy in both themes; these are its own colours.
SIDEBAR_TEXT = "#B9D0DA"
SIDEBAR_ACTIVE = "#ECB365"


class ThemeManager(QObject):
    changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.name = QSettings().value("theme", "dark")
        if self.name not in PALETTES:
            self.name = "dark"

    @property
    def colors(self):
        return PALETTES[self.name]

    def set(self, name: str):
        if name not in PALETTES:
            return
        self.name = name
        QSettings().setValue("theme", name)
        self.apply()
        self.changed.emit(name)

    def apply(self):
        QApplication.instance().setStyleSheet(build_stylesheet(self.colors))


theme = None  # created in app.main() once QApplication exists


def init_theme() -> ThemeManager:
    global theme
    theme = ThemeManager()
    return theme


def load_fonts() -> str:
    family = None
    for weight in ("Regular", "Medium", "SemiBold", "Bold"):
        fid = QFontDatabase.addApplicationFont(resource_path("fonts", f"Raleway-{weight}.ttf"))
        fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        family = family or (fams[0] if fams else None)
    return family or QApplication.font().family()


def mono_font(size: int = 10) -> QFont:
    f = QFontDatabase.systemFont(QFontDatabase.FixedFont)
    f.setPointSize(size)
    return f


def tinted_icon(name: str, color: str, size: int = 64) -> QIcon:
    """A monochrome PNG from resources, recoloured (uses the PNG's alpha as mask)."""
    src = QPixmap(resource_path(name))
    if src.isNull():
        return QIcon()
    src = src.scaled(size, size)
    pm = QPixmap(src.size())
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.drawPixmap(0, 0, src)
    p.setCompositionMode(QPainter.CompositionMode_SourceIn)
    p.fillRect(pm.rect(), QColor(color))
    p.end()
    return QIcon(pm)


def build_stylesheet(c: dict) -> str:
    return f"""
* {{ outline: none; }}
QWidget {{ color: {c['text']}; font-size: 10pt; }}
QMainWindow, #page, #mainStack, QScrollArea, #scrollBody {{ background: {c['bg']}; }}
QStackedWidget, QTabWidget > QWidget {{ background: transparent; }}
QDialog, QMessageBox, QInputDialog {{ background: {c['surface']}; }}
QToolTip {{ background: {c['surface2']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px 6px; }}

/* ---------- sidebar ---------- */
#sidebar {{ background: {c['sidebar']}; }}
#sidebar QLabel#brand {{ color: #FFFFFF; font-size: 15pt; font-weight: 700; }}
#sidebar QLabel#brandSub {{ color: {SIDEBAR_TEXT}; font-size: 8pt; letter-spacing: 2px; }}
#sidebar QLabel#version {{ color: #5F8597; font-size: 8pt; }}
#navButton {{
    background: transparent; color: {SIDEBAR_TEXT}; border: none; border-left: 3px solid transparent;
    border-radius: 0; text-align: left; padding: 11px 18px; font-size: 10.5pt; font-weight: 500;
}}
#navButton:hover {{ background: rgba(255,255,255,0.06); color: #FFFFFF; }}
#navButton:checked {{ background: rgba(236,179,101,0.12); color: {SIDEBAR_ACTIVE};
    border-left: 3px solid {SIDEBAR_ACTIVE}; font-weight: 700; }}

/* ---------- page furniture ---------- */
QLabel#pageTitle {{ font-size: 20pt; font-weight: 700; }}
QLabel#pageSubtitle {{ color: {c['muted']}; font-size: 10.5pt; }}
QLabel#cardTitle {{ font-size: 12pt; font-weight: 700; }}
QLabel#muted, QLabel#hint {{ color: {c['muted']}; }}
QLabel#hint {{ font-size: 9pt; }}
QLabel#fieldLabel {{ color: {c['muted']}; font-size: 9pt; font-weight: 600; }}
QLabel#warning {{ color: {c['warning']}; font-size: 9pt; }}
QLabel#error {{ color: {c['danger']}; font-size: 9pt; }}
QLabel#success {{ color: {c['success']}; font-size: 9pt; }}
QFrame#card {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 12px; }}
QFrame#card QLabel {{ background: transparent; }}
QFrame#featureCard {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 12px; }}
QFrame#featureCard:hover {{ border: 1px solid {c['accent']}; }}
QFrame#dropZone {{ background: {c['surface2']}; border: 2px dashed {c['border']}; border-radius: 12px; }}
QFrame#dropZone[active="true"] {{ border: 2px dashed {c['accent']}; }}
QFrame#divider {{ background: {c['border']}; max-height: 1px; min-height: 1px; border: none; }}
QFrame#card QLabel#preview {{ background: {c['surface2']}; border: 1px solid {c['border']}; border-radius: 8px; color: {c['muted']}; font-size: 8.5pt; }}
QLabel#badge {{ background: {c['surface2']}; color: {c['muted']}; border-radius: 8px; padding: 2px 8px; font-size: 8.5pt; }}

/* ---------- inputs ---------- */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QComboBox {{
    background: {c['input']}; color: {c['text']}; border: 1px solid {c['border']};
    border-radius: 8px; padding: 7px 9px; selection-background-color: {c['selection']};
    selection-color: {c['text']};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border: 1px solid {c['accent']};
}}
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled {{ color: {c['muted']}; background: {c['surface2']}; }}
QLineEdit[readOnly="true"] {{ background: {c['surface2']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {c['surface']}; border: 1px solid {c['border']};
    selection-background-color: {c['selection']}; selection-color: {c['text']}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 16px; border: none; }}

/* ---------- buttons ---------- */
QPushButton {{
    background: {c['surface2']}; color: {c['text']}; border: 1px solid {c['border']};
    border-radius: 8px; padding: 8px 16px; font-weight: 600;
}}
QPushButton:hover {{ border: 1px solid {c['accent']}; }}
QPushButton:pressed {{ background: {c['border']}; }}
QPushButton:disabled {{ color: {c['muted']}; border: 1px solid {c['border']}; background: {c['surface']}; }}
QPushButton[variant="primary"] {{ background: {c['accent']}; color: {c['on_accent']}; border: 1px solid {c['accent']}; }}
QPushButton[variant="primary"]:hover {{ background: {c['accent_hover']}; border: 1px solid {c['accent_hover']}; }}
QPushButton[variant="primary"]:disabled {{ background: {c['surface2']}; color: {c['muted']}; border: 1px solid {c['border']}; }}
QPushButton[variant="danger"] {{ background: transparent; color: {c['danger']}; border: 1px solid {c['danger']}; }}
QPushButton[variant="danger"]:hover {{ background: {c['danger']}; color: #FFFFFF; }}
QPushButton[variant="ghost"] {{ background: transparent; border: 1px solid transparent; color: {c['muted']}; padding: 6px 10px; }}
QPushButton[variant="ghost"]:hover {{ color: {c['text']}; border: 1px solid {c['border']}; }}
QToolButton#iconButton {{ background: transparent; border: none; border-radius: 6px; padding: 3px; }}
QToolButton#iconButton:hover {{ background: {c['surface2']}; }}
QToolButton#iconButton:checked {{ background: {c['surface2']}; }}

/* segmented control */
QPushButton#segment {{ border-radius: 0; padding: 8px 18px; background: {c['input']}; color: {c['muted']}; }}
QPushButton#segment:checked {{ background: {c['accent']}; color: {c['on_accent']}; border: 1px solid {c['accent']}; }}
QPushButton#segment[pos="first"] {{ border-top-left-radius: 8px; border-bottom-left-radius: 8px; }}
QPushButton#segment[pos="last"] {{ border-top-right-radius: 8px; border-bottom-right-radius: 8px; }}

QCheckBox, QRadioButton {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; border: 1px solid {c['border']}; background: {c['input']}; }}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: {c['accent']}; border: 1px solid {c['accent']}; }}

QProgressBar {{ background: {c['surface2']}; border: none; border-radius: 4px; height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 4px; }}

QListWidget {{ background: {c['input']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 4px; }}
QListWidget::item {{ padding: 8px; border-radius: 6px; }}
QListWidget::item:hover {{ background: {c['surface2']}; }}
QListWidget::item:selected {{ background: {c['selection']}; color: {c['text']}; }}

QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {c['muted']}; padding: 8px 16px; border-bottom: 2px solid transparent; font-weight: 600; }}
QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {c['accent']}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; width: 0; height: 0; }}

QMessageBox QPushButton, QDialog QPushButton {{ min-width: 80px; }}

QLabel#toast {{ background: {c['text']}; color: {c['bg']}; border-radius: 8px; padding: 9px 16px; font-weight: 600; }}
"""
