"""Hide a message inside an image, and reveal it again."""

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QPlainTextEdit, QSizePolicy

from ...core import CryptoError, stego
from ..widgets import (
    Card, Page, SecretField, button, copy_plain, describe_error, error, field, hbox, info,
    label, run_task, vbox,
)

IMAGE_FILTER = "Images (*.png *.bmp *.jpg *.jpeg *.webp *.tif *.tiff);;All files (*)"


class ImagePicker(Card):
    def __init__(self, title, subtitle, on_change=None):
        super().__init__(title, subtitle)
        self.path = None
        self.on_change = on_change
        self.preview = QLabel()
        self.preview.setFixedSize(96, 96)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setObjectName("preview")
        self.preview.setText("No image")
        self.name = label("No image selected", "muted", wrap=True)
        self.name.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.meta = label("", "hint", wrap=True)
        self.add(hbox(self.preview, vbox(self.name, self.meta, hbox(button("Choose image…", slot=self.choose), None), None),
                      spacing=14))

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose an image", "", IMAGE_FILTER)
        if not path:
            return
        try:
            cap = stego.capacity_chars(path)
        except CryptoError as e:
            error(self, "Can't use this image", str(e))
            return
        self.path = path
        pm = QPixmap(path)
        self.preview.setPixmap(pm.scaled(96, 96, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.name.setText(os.path.basename(path))
        self.name.setObjectName("")
        self.name.setStyle(self.name.style())
        self.capacity = cap
        self.meta.setText(f"{pm.width()} × {pm.height()} px · holds about {cap:,} characters")
        if self.on_change:
            self.on_change()


class StegoPage(Page):
    def __init__(self):
        super().__init__("Steganography",
                         "Hide a secret message inside an ordinary-looking picture. "
                         "Add a password so that only people who know it can read the message.")

        # ---- hide
        self.cover = ImagePicker("Hide a message", "Choose a cover image. Larger images hold longer messages.",
                                 self._update_count)
        self.message = QPlainTextEdit()
        self.message.setPlaceholderText("Your secret message…")
        self.message.setMinimumHeight(150)
        self.message.textChanged.connect(self._update_count)
        self.count = label("", "hint")
        self.hide_pw = SecretField("Optional, strongly recommended", copy=False)
        self.hide_pw.textChanged.connect(self._update_count)
        self.hide_btn = button("Hide message and save PNG…", "primary", self.hide_message)
        self.cover.add(field("Message", self.message))
        self.cover.add(self.count)
        self.cover.add(field("Password", self.hide_pw,
                             "Without a password, anyone who suspects the image can extract the message."))
        self.cover.add(hbox(self.hide_btn, None))
        self.cover.add(label("The result is saved as PNG. Don't convert it to JPEG or send it through apps "
                             "that compress photos (WhatsApp, Facebook…): that destroys the hidden message. "
                             "Send it as a file instead.", "hint", wrap=True))

        # ---- reveal
        self.secret_img = ImagePicker("Reveal a message", "Choose an image that contains a hidden message.")
        self.reveal_pw = SecretField("Only if the message has a password", copy=False)
        self.reveal_btn = button("Reveal message", "primary", self.reveal_message)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("The hidden message appears here.")
        self.output.setMinimumHeight(150)
        self.secret_img.add(field("Password", self.reveal_pw))
        self.secret_img.add(hbox(self.reveal_btn, None, button("Copy", "ghost", self._copy)))
        self.secret_img.add(self.output)
        self.secret_img.body.addStretch(1)

        row = QHBoxLayout()
        row.setSpacing(18)
        row.addWidget(self.cover, 1)
        row.addWidget(self.secret_img, 1)
        self.content.addLayout(row)
        self.content.addStretch(1)
        self._update_count()

    def _update_count(self):
        n = len(self.message.toPlainText().encode("utf-8"))
        cap = getattr(self.cover, "capacity", None)
        if cap is None:
            self.count.setText(f"{n:,} characters")
            return
        role = "error" if n > cap else "hint"
        extra = "  (too long for this image)" if n > cap else ""
        if self.hide_pw.text():
            extra += "  (encryption adds ~30%)"
        self.count.setText(f"{n:,} / {cap:,} characters{extra}")
        self.count.setObjectName(role)
        self.count.setStyle(self.count.style())

    def hide_message(self):
        if not self.cover.path:
            return error(self, "No image", "Choose a cover image first.")
        msg, pw = self.message.toPlainText(), self.hide_pw.text()
        if not msg:
            return error(self, "No message", "Type the message to hide.")
        base = os.path.splitext(os.path.basename(self.cover.path))[0] + "_hidden.png"
        dest, _ = QFileDialog.getSaveFileName(self, "Save image with hidden message",
                                              os.path.join(os.path.dirname(self.cover.path), base),
                                              "PNG image (*.png)")
        if not dest:
            return
        if os.path.abspath(dest) == os.path.abspath(self.cover.path):
            return error(self, "Choose another name", "Save to a new file so the original image is kept.")
        src = self.cover.path

        def done(out):
            info(self, "Message hidden", f"Saved {os.path.basename(out)}",
                 "Protected with a password." if pw else "No password: anyone who extracts it can read it.")
        run_task(lambda: stego.hide(src, msg, dest, pw), done,
                 lambda e: error(self, "Could not hide the message", describe_error(e)),
                 busy_widgets=(self.hide_btn,))

    def reveal_message(self):
        if not self.secret_img.path:
            return error(self, "No image", "Choose the image to read.")
        src, pw = self.secret_img.path, self.reveal_pw.text()

        def failed(e):
            self.output.clear()
            if isinstance(e, stego.PasswordRequired):
                self.reveal_pw.edit.setFocus()
            error(self, "Nothing revealed", describe_error(e))
        run_task(lambda: stego.reveal(src, pw), self.output.setPlainText, failed,
                 busy_widgets=(self.reveal_btn,))

    def _copy(self):
        if self.output.toPlainText():
            copy_plain(self.output.toPlainText(), self)
