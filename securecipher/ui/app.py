"""Main window and application entry point."""

import os
import sys

from PySide6.QtCore import QCoreApplication, Qt, QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .. import APP_NAME, __version__
from ..paths import resource_path
from . import theme as theme_mod

NAV = ["Home", "Text", "Files", "Steganography", "Password vault", "Settings"]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        from .pages.files_page import FilesPage
        from .pages.home_page import HomePage
        from .pages.settings_page import SettingsPage
        from .pages.stego_page import StegoPage
        from .pages.text_page import TextPage
        from .pages.vault_page import VaultPage

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(resource_path("app_icon.png")))
        self.setMinimumSize(980, 640)

        self.pages = [HomePage(), TextPage(), FilesPage(), StegoPage(), VaultPage(), SettingsPage()]
        self.pages[0].navigate.connect(self.go)
        self.stack = QStackedWidget()
        self.stack.setObjectName("mainStack")
        for p in self.pages:
            self.stack.addWidget(p)

        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(220)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 22, 0, 16)
        sl.setSpacing(2)
        logo = QLabel()
        logo.setPixmap(theme_mod.tinted_icon("shield_mask.png", theme_mod.SIDEBAR_ACTIVE, 96).pixmap(34, 34))
        brand = QLabel("SecureCipher")
        brand.setObjectName("brand")
        head = QHBoxLayout()
        head.setContentsMargins(18, 0, 18, 20)
        head.setSpacing(10)
        head.addWidget(logo)
        head.addWidget(brand)
        head.addStretch(1)
        sl.addLayout(head)

        self.nav = QButtonGroup(self)
        for i, name in enumerate(NAV):
            b = QPushButton(name)
            b.setObjectName("navButton")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.nav.addButton(b, i)
            if name == "Settings":
                sl.addStretch(1)
            sl.addWidget(b)
        self.nav.idClicked.connect(self.go)
        ver = QLabel(f"Version {__version__}")
        ver.setObjectName("version")
        ver.setContentsMargins(21, 10, 0, 0)
        sl.addWidget(ver)

        central = QWidget()
        lay = QHBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(side)
        lay.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.go(0)

    def go(self, index: int):
        self.nav.button(index).setChecked(True)
        self.stack.setCurrentIndex(index)

    def closeEvent(self, e):
        self.pages[4].shutdown()
        super().closeEvent(e)


def main():
    QCoreApplication.setOrganizationName(APP_NAME)
    QCoreApplication.setApplicationName(APP_NAME)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    if sys.platform == "win32":
        try:  # own taskbar icon instead of python.exe's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Mubashir.SecureCipher")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(resource_path("app_icon.png")))
    family = theme_mod.load_fonts()
    font = QFont(family, 10)
    app.setFont(font)
    theme_mod.init_theme().apply()
    win = MainWindow()
    win.resize(1240, 800)
    win.show()
    smoke = os.environ.get("SECURECIPHER_SMOKE_TEST")
    if smoke:
        QTimer.singleShot(1500, lambda: _smoke_test(app, win, smoke))
    return app.exec()


def _smoke_test(app, win, out_path):
    """Used by CI on the packaged executable: check resources, save a screenshot, exit."""
    missing = [n for n in ("app_icon.png", "shield_mask.png", "copy.png", "view.png", "hide.png",
                           "fonts/Raleway-Regular.ttf") if not os.path.exists(resource_path(n))]
    win.grab().save(out_path)
    if missing:
        print("missing resources:", missing, file=sys.stderr)
    app.exit(1 if missing else 0)
