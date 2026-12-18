"""Appearance, security preferences and information about the app."""

import os
import webbrowser

from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QSpinBox

from ... import __version__
from ...paths import data_dir
from .. import theme as theme_mod
from ..widgets import CLIPBOARD_CLEAR_SECONDS, Card, Page, Segmented, button, field, hbox, label, vbox
from .vault_page import AUTO_LOCK_MINUTES

REPO_URL = "https://github.com/Mubashirr101/securecipher"


class SettingsPage(Page):
    def __init__(self):
        super().__init__("Settings", "Appearance, security preferences and information about SecureCipher.")
        s = QSettings()

        self.theme_choice = Segmented(["Dark", "Light"])
        self.theme_choice.group.button(0 if theme_mod.theme.name == "dark" else 1).setChecked(True)
        self.theme_choice.changed.connect(lambda i: theme_mod.theme.set("dark" if i == 0 else "light"))
        theme_mod.theme.changed.connect(
            lambda name: self.theme_choice.group.button(0 if name == "dark" else 1).setChecked(True))
        look = Card("Appearance")
        look.add(field("Theme", self.theme_choice))
        look.body.addStretch(1)

        self.lock_min = QSpinBox()
        self.lock_min.setRange(0, 120)
        self.lock_min.setSuffix(" min")
        self.lock_min.setSpecialValueText("Never")
        self.lock_min.setValue(int(s.value("auto_lock_minutes", AUTO_LOCK_MINUTES)))
        self.lock_min.valueChanged.connect(lambda v: QSettings().setValue("auto_lock_minutes", v))
        self.clip_sec = QSpinBox()
        self.clip_sec.setRange(0, 600)
        self.clip_sec.setSuffix(" s")
        self.clip_sec.setSpecialValueText("Never")
        self.clip_sec.setValue(int(s.value("clipboard_clear_seconds", CLIPBOARD_CLEAR_SECONDS)))
        self.clip_sec.valueChanged.connect(lambda v: QSettings().setValue("clipboard_clear_seconds", v))
        sec = Card("Security")
        sec.add(hbox(field("Lock the vault after inactivity", self.lock_min),
                     field("Clear copied passwords from the clipboard after", self.clip_sec), None, spacing=24))
        loc = label(f"Vault location: {data_dir()}", "hint")
        loc.setTextInteractionFlags(Qt.TextSelectableByMouse)
        sec.add(hbox(loc, None,
                     button("Open folder", "ghost",
                            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(data_dir())))))

        about = Card(f"About SecureCipher {__version__}")
        about.add(label(
            "Hey there! 👋 I'm <b>Mubashir Shaikh</b>, the developer behind SecureCipher. As a cybersecurity "
            "enthusiast, I wanted a tool that puts privacy first and makes strong encryption, steganography "
            "and a password manager easy to use, especially for Windows users who'd rather not use "
            "command-line tools.<br><br>Happy encrypting! 🔒", "muted", wrap=True))
        about.add(label("Licensed under the GNU GPL v3. Your data never leaves this computer.", "hint", wrap=True))
        about.add(hbox(
            button("Source code on GitHub", slot=lambda: webbrowser.open(REPO_URL)),
            button("Report a problem", slot=lambda: webbrowser.open(REPO_URL + "/issues")),
            button("Twitter", "ghost", lambda: webbrowser.open("https://twitter.com/skmubashirrr")),
            button("Email", "ghost", lambda: webbrowser.open(
                "mailto:mubashirshaikh1666@gmail.com?subject=Feedback%20for%20SecureCipher")),
            None))

        row = hbox(look, sec, spacing=18)
        row.setStretch(1, 2)
        self.content.addLayout(row)
        self.content.addWidget(about)
        self.content.addStretch(1)
