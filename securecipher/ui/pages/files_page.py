"""Encrypt and decrypt files of any size, with drag and drop."""

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFileDialog, QFrame, QProgressBar

from ...core import CryptoError, files
from ...core.keys import generate_key, parse_raw_key
from ..widgets import (
    Card, Page, SecretField, button, confirm, describe_error, error, field, hbox, info,
    label, run_task, show_qr, toast, vbox,
)


def human_size(n: int) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:,.0f} {unit}" if unit == "bytes" else f"{n:,.1f} {unit}"
        n /= 1024


class DropZone(QFrame):
    def __init__(self, on_file):
        super().__init__()
        self.on_file = on_file
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(170)
        self.title = label("Drop a file here", "cardTitle")
        self.title.setAlignment(Qt.AlignCenter)
        self.detail = label("or", "muted")
        self.detail.setAlignment(Qt.AlignCenter)
        self.browse = button("Browse…", slot=self._browse)
        self.setLayout(vbox(None, self.title, self.detail, hbox(None, self.browse, None), None,
                            spacing=8, margins=(20, 20, 20, 20)))

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a file")
        if path:
            self.on_file(path)

    def _set_active(self, on):
        self.setProperty("active", "true" if on else "false")
        self.setStyle(self.style())

    def dragEnterEvent(self, e):
        urls = e.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile() and os.path.isfile(urls[0].toLocalFile()):
            e.acceptProposedAction()
            self._set_active(True)

    def dragLeaveEvent(self, e):
        self._set_active(False)

    def dropEvent(self, e):
        self._set_active(False)
        self.on_file(e.mimeData().urls()[0].toLocalFile())
        e.acceptProposedAction()


class FilesPage(Page):
    def __init__(self):
        super().__init__("File encryption",
                         "Lock any file (documents, photos, archives) with a key or passphrase. "
                         "Files of any size are supported.")
        self.path = None

        self.drop = DropZone(self.set_file)
        file_card = Card("1. Choose a file")
        file_card.add(self.drop)

        self.secret = SecretField("Passphrase or generated key", mono=True)
        self.delete_original = QCheckBox("Delete the original file after it succeeds")
        self.delete_original.setToolTip("Off by default. The original is removed only after the new "
                                        "file has been fully written.")
        key_card = Card("2. Key or passphrase")
        key_card.add(field("Key or passphrase", hbox(self.secret, button("Generate key", slot=self._gen_key),
                                                     button("QR", slot=self._key_qr, tooltip="Show the key as a QR code")),
                           "You need exactly the same key or passphrase to decrypt. If you lose it, "
                           "the file cannot be recovered."))
        key_card.add(self.delete_original)

        self.enc_btn = button("Encrypt file", "primary", self.encrypt)
        self.dec_btn = button("Decrypt file", slot=self.decrypt)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.hide()
        self.status = label("", "muted", wrap=True)
        run_card = Card("3. Run")
        run_card.add(hbox(self.enc_btn, self.dec_btn, None))
        run_card.add(self.progress)
        run_card.add(self.status)

        self.content.addWidget(file_card)
        row = hbox(key_card, run_card, spacing=18)
        row.setStretch(0, 3)
        row.setStretch(1, 2)
        self.content.addLayout(row)
        self.content.addStretch(1)
        self._busy = (self.enc_btn, self.dec_btn, self.drop.browse)

    def set_file(self, path):
        if not os.path.isfile(path):
            error(self, "Not a file", f"{path} is not a file.")
            return
        self.path = path
        self.drop.title.setText(os.path.basename(path))
        size = os.path.getsize(path)
        kind = "SecureCipher encrypted file" if path.lower().endswith(files.ENCRYPTED_SUFFIX) else "File"
        self.drop.detail.setText(f"{kind} · {human_size(size)} · {os.path.dirname(path)}")
        self.drop.browse.setText("Choose another…")
        self._status("")

    def _gen_key(self):
        self.secret.setText(generate_key())
        self.secret.reveal(True)
        toast(self, "New random key generated. Save it somewhere safe.")

    def _key_qr(self):
        if not self.secret.text():
            return toast(self, "Type or generate a key first")
        show_qr(self, "Your key", self.secret.text(),
                "Anyone who sees this code can read your key. Show it only to the person you trust.", danger=True)

    def _status(self, text, role="muted"):
        self.status.setText(text)
        self.status.setObjectName(role)
        self.status.setStyle(self.status.style())

    def _check(self):
        if not self.path:
            self._status("Choose a file first.", "error")
            return False
        if not os.path.isfile(self.path):
            self._status("The selected file no longer exists.", "error")
            return False
        if not self.secret.text():
            self._status("Enter the key or passphrase.", "error")
            return False
        return True

    def _choose_dest(self, default):
        if not os.path.exists(default):
            return default
        path, _ = QFileDialog.getSaveFileName(
            self, f"{os.path.basename(default)} already exists. Save as…", default)
        return path or None

    def encrypt(self):
        if not self._check():
            return
        if self.path.lower().endswith(files.ENCRYPTED_SUFFIX) and not confirm(
                self, "Already encrypted?", "This file looks already encrypted. Encrypt it again?"):
            return
        dest = self._choose_dest(files.default_encrypted_name(self.path))
        if dest:
            self._start(files.encrypt_file, dest, "Encrypted")

    def decrypt(self):
        if not self._check():
            return
        dest = self._choose_dest(files.default_decrypted_name(self.path))
        if dest:
            self._start(files.decrypt_file, dest, "Decrypted")

    def _start(self, fn, dest, verb):
        src, secret, delete = self.path, self.secret.text(), self.delete_original.isChecked()
        self.progress.setValue(0)
        self.progress.show()
        self._status("Working…" if parse_raw_key(secret) else "Deriving key from passphrase…")

        def work(progress):
            fn(src, dest, secret, progress)
            if delete:
                os.remove(src)
            return dest

        def on_progress(done, total):
            self.progress.setValue(100 if total == 0 else int(done * 100 / total))
            self._status(f"{verb[:-1]}ing… {human_size(done * 1024)} of {human_size(total * 1024)}")

        def done(out):
            self.progress.setValue(100)
            msg = f"{verb} to {os.path.basename(out)}" + (" and removed the original." if delete else ".")
            self._status("✓ " + msg, "success")
            if delete:
                self.set_file(out)
                self._status("✓ " + msg, "success")
            info(self, f"File {verb.lower()}", msg, f"Saved in {os.path.dirname(out)}")

        def failed(e):
            self.progress.hide()
            self._status(describe_error(e), "error")

        run_task(work, done, failed, on_progress, busy_widgets=self._busy)
