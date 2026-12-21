"""Encrypt and decrypt text with AES-GCM, RSA or the classical Vigenère cipher."""

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog,
    QLineEdit, QPlainTextEdit, QSpinBox, QStackedWidget, QWidget,
)

from ...core import CryptoError, rsa
from ...core.keys import generate_key
from ...core.text import decrypt_text, encrypt_text, vigenere
from .. import theme as theme_mod
from ..widgets import (
    Card, Page, SecretField, Segmented, button, copy_plain, describe_error, error, field,
    hbox, info, label, offer, run_task, show_qr, toast, vbox,
)

AES, RSA, VIG = range(3)


class KeySlot(QWidget):
    """Shows which PEM key is loaded and lets the user load or clear it."""

    def __init__(self, caption: str, hint: str, private: bool):
        super().__init__()
        self.private = private
        self.key = None
        self.name = label("Not loaded", "muted")
        self.load_btn = button("Load…", slot=self.load)
        self.clear_btn = button("Clear", "ghost", slot=self.clear)
        self.clear_btn.hide()
        self.setLayout(vbox(label(caption, "fieldLabel"),
                            hbox(self.name, None, self.clear_btn, self.load_btn),
                            label(hint, "hint", wrap=True), spacing=4))

    def load(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose key file", "",
                                              "PEM key files (*.pem *.key);;All files (*)")
        if not path:
            return
        try:
            with open(path, "rb") as f:
                pem = f.read(1024 * 1024)
            if self.private:
                pw = ""
                if rsa.private_key_is_encrypted(pem):
                    pw, ok = QInputDialog.getText(self, "Key passphrase",
                                                  "This private key is protected.\nEnter its passphrase:",
                                                  QLineEdit.Password)
                    if not ok:
                        return
                self.key = rsa.load_private_key(pem, pw)
            else:
                self.key = rsa.load_public_key(pem)
        except (CryptoError, OSError) as e:
            error(self, "Could not load key", describe_error(e))
            return
        bits = self.key.key_size
        self.name.setText(f"{os.path.basename(path)}  ·  RSA {bits}")
        self.name.setObjectName("success")
        self.name.setStyle(self.name.style())
        self.clear_btn.show()

    def clear(self):
        self.key = None
        self.name.setText("Not loaded")
        self.name.setObjectName("muted")
        self.name.setStyle(self.name.style())
        self.clear_btn.hide()


class KeyPairDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Generate RSA key pair")
        self.setMinimumWidth(440)
        self.bits = QSpinBox()
        self.bits.setRange(2048, 4096)
        self.bits.setSingleStep(1024)
        self.bits.setValue(rsa.DEFAULT_BITS)
        self.bits.setSuffix(" bits")
        self.pw = SecretField("Optional, recommended", copy=False)
        self.pw2 = SecretField("Repeat passphrase", copy=False)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Generate and save…")
        bb.button(QDialogButtonBox.Ok).setProperty("variant", "primary")
        bb.accepted.connect(self._check)
        bb.rejected.connect(self.reject)
        self.err = label("", "error", wrap=True)
        lay = vbox(
            label("Creates private_key.pem (keep it secret) and public_key.pem (share it). "
                  "People encrypt messages to you with your public key; only your private key "
                  "can decrypt them.", "muted", wrap=True),
            field("Key size", self.bits),
            field("Private key passphrase", self.pw,
                  "Protects the private key file if someone copies it."),
            self.pw2, self.err, bb, spacing=12, margins=(20, 20, 20, 20))
        self.setLayout(lay)

    def _check(self):
        if self.pw.text() != self.pw2.text():
            self.err.setText("The passphrases don't match.")
            return
        if self.pw.text() and len(self.pw.text()) < 8:
            self.err.setText("Use at least 8 characters, or leave it empty.")
            return
        self.accept()


class TextPage(Page):
    def __init__(self):
        super().__init__("Text encryption",
                         "Encrypt a message so only someone with the key can read it, then send the "
                         "encrypted text any way you like.")
        self.method = Segmented(["AES-256 (recommended)", "RSA public key", "Vigenère (classic)"])
        self.method.changed.connect(self._method_changed)

        # --- AES options
        self.secret = SecretField("Passphrase or generated key", mono=True)
        aes_opts = QWidget()
        aes_opts.setLayout(vbox(
            field("Key or passphrase", hbox(self.secret, button("Generate key", slot=self._gen_key),
                                                  button("QR", slot=self._key_qr, tooltip="Show the key as a QR code")),
                  "Use a passphrase of 8+ characters, or generate a random key and share it "
                  "securely with the recipient. Anyone with it can read the message."),
            spacing=8))

        # --- RSA options
        self.pub = KeySlot("Public key", "Encrypting: the recipient's public key. "
                                         "Decrypting: optional, the sender's key to verify the signature.",
                           private=False)
        self.priv = KeySlot("Private key", "Decrypting: your private key. "
                                           "Encrypting: optional, signs the message as you.",
                            private=True)
        rsa_opts = QWidget()
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.addWidget(self.pub, 0, 0, Qt.AlignTop)
        grid.addWidget(self.priv, 0, 1, Qt.AlignTop)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setContentsMargins(0, 0, 0, 0)
        rsa_opts.setLayout(vbox(grid, hbox(button("Generate key pair…", slot=self._gen_pair), None)))

        # --- Vigenère options
        self.vkey = QLineEdit()
        self.vkey.setPlaceholderText("Letters only, e.g. LEMON")
        vig_opts = QWidget()
        vig_opts.setLayout(vbox(
            field("Keyword", self.vkey),
            label("⚠  The Vigenère cipher is a historical cipher for learning and puzzles. "
                  "It can be broken by hand: never use it for real secrets.", "warning", wrap=True)))

        self.options = QStackedWidget()
        for w in (aes_opts, rsa_opts, vig_opts):
            self.options.addWidget(w)

        settings = Card("Method")
        settings.add(self.method)
        settings.add(self.options)
        self.content.addWidget(settings)

        # --- text areas
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Type or paste the text to encrypt or decrypt…")
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("The result appears here.")
        self.output.setFont(theme_mod.mono_font())
        for t in (self.input, self.output):
            t.setMinimumHeight(220)

        self.enc_btn = button("Encrypt", "primary", self.encrypt)
        self.dec_btn = button("Decrypt", slot=self.decrypt)
        self.status = label("", "muted", wrap=True)

        in_card = Card()
        in_card.add(hbox(label("Input", "cardTitle"), None,
                         button("Paste", "ghost", self._paste), button("Clear", "ghost", self.input.clear)))
        in_card.add(self.input)
        in_card.add(hbox(self.enc_btn, self.dec_btn, None))
        out_card = Card()
        out_card.add(hbox(label("Result", "cardTitle"), None,
                          button("Use as input", "ghost", self._swap, "Move the result to the input box"),
                          button("QR", "ghost", self._out_qr, "Show the result as a QR code"),
                          button("Copy", "ghost", self._copy)))
        out_card.add(self.output)
        out_card.add(self.status)
        row = QHBoxLayout()
        row.setSpacing(18)
        row.addWidget(in_card, 1)
        row.addWidget(out_card, 1)
        self.content.addLayout(row)
        self.content.addStretch(1)

    # ----------------------------------------------------------- actions
    def _method_changed(self, i):
        self.options.setCurrentIndex(i)
        self._set_status("")

    def _gen_key(self):
        self.secret.setText(generate_key())
        self.secret.reveal(True)
        toast(self, "New random key generated. Save it somewhere safe.")

    def _key_qr(self):
        if not self.secret.text():
            return toast(self, "Type or generate a key first")
        show_qr(self, "Your key", self.secret.text(),
                "Anyone who sees this code can read your key. Show it only to the person you trust.", danger=True)

    def _out_qr(self):
        if not self.output.toPlainText():
            return toast(self, "There is no result yet")
        show_qr(self, "Result as a QR code", self.output.toPlainText(),
                "Encrypted text is safe to show; a decrypted message is not.")

    def _paste(self):
        from PySide6.QtWidgets import QApplication
        self.input.setPlainText(QApplication.clipboard().text())

    def _swap(self):
        if self.output.toPlainText():
            self.input.setPlainText(self.output.toPlainText())
            self.output.clear()
            self._set_status("")

    def _copy(self):
        if self.output.toPlainText():
            copy_plain(self.output.toPlainText(), self)

    def _set_status(self, text, role="muted"):
        self.status.setText(text)
        self.status.setObjectName(role)
        self.status.setStyle(self.status.style())

    def _show(self, result, status="", role="success"):
        self.output.setPlainText(result)
        self._set_status(status, role)

    def _fail(self, e):
        self.output.clear()
        self._set_status(describe_error(e), "error")

    def _run(self, fn, status):
        self._set_status("Working…")
        run_task(fn, lambda r: self._show(r, status), self._fail,
                 busy_widgets=(self.enc_btn, self.dec_btn))

    def encrypt(self):
        text = self.input.toPlainText()
        if not text:
            return self._fail(CryptoError("Type the text to encrypt first."))
        m = self.method.index()
        if m == AES:
            secret = self.secret.text()
            if not secret:
                return self._fail(CryptoError("Enter a passphrase or generate a key."))
            self._run(lambda: encrypt_text(text, secret), "Encrypted with AES-256-GCM.")
        elif m == RSA:
            if self.pub.key is None:
                return self._fail(CryptoError("Load the recipient's public key."))
            pub, priv = self.pub.key, self.priv.key
            note = "Encrypted and signed with your private key." if priv else \
                "Encrypted (not signed: load your private key to sign)."
            self._run(lambda: rsa.encrypt(text, pub, priv), note)
        else:
            try:
                self._show(vigenere(text, self.vkey.text()), "Encoded with Vigenère (not secure).", "warning")
            except CryptoError as e:
                self._fail(e)

    def decrypt(self):
        text = self.input.toPlainText()
        if not text.strip():
            return self._fail(CryptoError("Paste the encrypted text into the input box first."))
        m = self.method.index()
        if m == AES:
            secret = self.secret.text()
            self._run(lambda: decrypt_text(text, secret), "Decrypted. The text was not modified.")
        elif m == RSA:
            if self.priv.key is None:
                return self._fail(CryptoError("Load your private key to decrypt."))
            priv, pub = self.priv.key, self.pub.key

            def done(res):
                msgs = {
                    "verified": ("Decrypted. ✓ Signature verified: sent by the owner of the loaded public key.", "success"),
                    "not-checked": ("Decrypted. The message is signed: load the sender's public key to verify it.", "warning"),
                    "unsigned": ("Decrypted. The message was not signed, so the sender is not proven.", "warning"),
                }
                self._show(res.text, *msgs[res.signature])
            self._set_status("Working…")
            run_task(lambda: rsa.decrypt(text, priv, pub), done, self._fail,
                     busy_widgets=(self.enc_btn, self.dec_btn))
        else:
            try:
                self._show(vigenere(text, self.vkey.text(), decrypt=True), "Decoded with Vigenère.", "warning")
            except CryptoError as e:
                self._fail(e)

    def _gen_pair(self):
        dlg = KeyPairDialog(self)
        if not dlg.exec():
            return
        folder = QFileDialog.getExistingDirectory(self, "Choose a folder for the key files")
        if not folder:
            return
        priv_path = os.path.join(folder, "private_key.pem")
        pub_path = os.path.join(folder, "public_key.pem")
        existing = [p for p in (priv_path, pub_path) if os.path.exists(p)]
        if existing:
            from ..widgets import confirm
            if not confirm(self, "Replace keys?",
                           "This folder already has key files:\n" + "\n".join(existing) +
                           "\n\nReplacing a private key makes messages encrypted to it unreadable.",
                           yes="Replace", danger=True):
                return
        bits, pw = dlg.bits.value(), dlg.pw.text()

        def work():
            priv, pub = rsa.generate_keypair(bits, pw)
            _write_private(priv_path, priv)
            with open(pub_path, "wb") as f:
                f.write(pub)
            return pub

        def done(pub):
            if offer(self, "Keys created",
                     f"Saved to {folder}:\n\n• public_key.pem: share this with people who send you messages\n"
                     f"• private_key.pem: keep this secret{' (protected by your passphrase)' if pw else ''}",
                     "Show public key as QR"):
                show_qr(self, "Your public key", pub.decode("ascii"),
                        "Let someone scan this to send you encrypted messages. A public key is safe to share.")

        run_task(work, done, lambda e: error(self, "Key generation failed", describe_error(e)))


def _write_private(path: str, data: bytes):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
