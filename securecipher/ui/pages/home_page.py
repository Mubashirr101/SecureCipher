"""Welcome page with an overview of each tool."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel

from .. import theme as theme_mod
from ..widgets import Page, button, hbox, label, vbox

FEATURES = [
    ("Text encryption", 1,
     "Encrypt messages with AES-256 and a passphrase, or with RSA public keys so only the "
     "intended person can read them, and prove who sent them with signatures."),
    ("File encryption", 2,
     "Lock documents, photos or whole archives of any size. Tampering or a wrong key is always "
     "detected; your original file is kept unless you choose otherwise."),
    ("Steganography", 3,
     "Hide a message inside an ordinary picture, optionally password-protected, so nobody even "
     "knows there is a secret."),
    ("Password vault", 4,
     "Keep all your logins in one encrypted vault protected by a single master password, with a "
     "strong password generator and auto-lock."),
]

TIPS = [
    "Share keys and passphrases through a different channel than the encrypted data.",
    "A long passphrase made of several random words is both strong and memorable.",
    "Nothing is ever sent over the internet: everything happens on this computer.",
]


class FeatureCard(QFrame):
    clicked = Signal(int)

    def __init__(self, title, index, text):
        super().__init__()
        self.index = index
        self.setObjectName("featureCard")
        self.setCursor(Qt.PointingHandCursor)
        open_btn = button("Open →", "ghost", lambda: self.clicked.emit(self.index))
        self.setLayout(vbox(label(title, "cardTitle"), label(text, "muted", wrap=True), None,
                            hbox(None, open_btn), spacing=8, margins=(20, 18, 20, 14)))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.index)
        super().mouseReleaseEvent(e)


class HomePage(Page):
    navigate = Signal(int)

    def __init__(self):
        super().__init__("Welcome to SecureCipher",
                         "Strong, friendly encryption for everyday files, messages and passwords.")
        self.logo = QLabel()
        self.logo.setFixedSize(84, 84)
        self._paint_logo()
        if theme_mod.theme:
            theme_mod.theme.changed.connect(lambda *_: self._paint_logo())
        intro = label("Pick a tool to get started. Everything runs locally and uses modern, "
                      "authenticated encryption (AES-256-GCM, RSA-OAEP/PSS, scrypt).", "muted", wrap=True)
        self.content.addLayout(hbox(self.logo, vbox(None, intro, None), spacing=18))

        grid = QGridLayout()
        grid.setSpacing(18)
        for i, (title, idx, text) in enumerate(FEATURES):
            card = FeatureCard(title, idx, text)
            card.setMinimumHeight(150)
            card.clicked.connect(self.navigate.emit)
            grid.addWidget(card, i // 2, i % 2)
        self.content.addLayout(grid)

        self.content.addWidget(label("Good habits", "cardTitle"))
        for tip in TIPS:
            self.content.addWidget(label("•  " + tip, "muted", wrap=True))
        self.content.addStretch(1)

    def _paint_logo(self):
        color = theme_mod.theme.colors["accent"] if theme_mod.theme else "#ECB365"
        icon = theme_mod.tinted_icon("shield_mask.png", color, 168)
        self.logo.setPixmap(icon.pixmap(84, 84))
