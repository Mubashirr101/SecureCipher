"""Encrypt and decrypt files of any size, with drag and drop."""

import os
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFileDialog, QFrame, QMenu, QProgressBar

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
    def __init__(self, on_paths):
        super().__init__()
        self.on_paths = on_paths
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(170)
        self.title = label("Drop files or a folder here", "cardTitle")
        self.title.setAlignment(Qt.AlignCenter)
        self.detail = label("or", "muted")
        self.detail.setAlignment(Qt.AlignCenter)
        self.browse = button("Browse…")
        menu = QMenu(self.browse)
        menu.addAction("Choose files…", self._browse)
        menu.addAction("Choose a folder…", self._browse_folder)
        self.browse.setMenu(menu)
        self.setLayout(vbox(None, self.title, self.detail, hbox(None, self.browse, None), None,
                            spacing=8, margins=(20, 20, 20, 20)))

    def _browse(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Choose one or more files")
        if paths:
            self.on_paths(paths)

    def _browse_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Choose a folder")
        if path:
            self.on_paths([path])

    def _set_active(self, on):
        self.setProperty("active", "true" if on else "false")
        self.setStyle(self.style())

    def dragEnterEvent(self, e):
        urls = e.mimeData().urls()
        if urls and all(u.isLocalFile() and os.path.exists(u.toLocalFile()) for u in urls):
            e.acceptProposedAction()
            self._set_active(True)

    def dragLeaveEvent(self, e):
        self._set_active(False)

    def dropEvent(self, e):
        self._set_active(False)
        self.on_paths([u.toLocalFile() for u in e.mimeData().urls()])
        e.acceptProposedAction()


class FilesPage(Page):
    def __init__(self):
        super().__init__("File encryption",
                         "Lock any file (documents, photos, archives) with a key or passphrase. "
                         "Choose one file, several, or a whole folder. Any size is supported.")
        self.paths = []

        self.drop = DropZone(self.set_paths)
        file_card = Card("1. Choose files or a folder")
        file_card.add(self.drop)

        self.secret = SecretField("Passphrase or generated key", mono=True)
        self.delete_original = QCheckBox("Delete the originals after it succeeds")
        self.delete_original.setToolTip("Off by default. Originals are removed only after the new "
                                        "file has been fully written.")
        self.pack = QCheckBox("Pack everything into one encrypted file (also hides the file names)")
        self.pack.setChecked(True)
        self.pack.hide()
        key_card = Card("2. Key or passphrase")
        key_card.add(field("Key or passphrase", hbox(self.secret, button("Generate key", slot=self._gen_key),
                                                     button("QR", slot=self._key_qr, tooltip="Show the key as a QR code")),
                           "You need exactly the same key or passphrase to decrypt. If you lose it, "
                           "the file cannot be recovered."))
        key_card.add(self.pack)
        key_card.add(self.delete_original)

        self.enc_btn = button("Encrypt", "primary", self.encrypt)
        self.dec_btn = button("Decrypt", slot=self.decrypt)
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

    @property
    def path(self):
        """The chosen file when there is exactly one, else None."""
        return self.paths[0] if len(self.paths) == 1 else None

    def set_file(self, path):
        self.set_paths([path])

    def set_paths(self, paths):
        missing = [p for p in paths if not os.path.exists(p)]
        if missing or not paths:
            error(self, "Not a file", f"{missing[0] if missing else 'That'} is not a file or folder.")
            return
        self.paths = list(paths)
        folders = [p for p in paths if os.path.isdir(p)]
        parent = os.path.dirname(os.path.abspath(paths[0]))
        if len(paths) == 1:
            path = paths[0]
            self.drop.title.setText(os.path.basename(os.path.abspath(path)) or path)
            if folders:
                self.drop.detail.setText(f"Folder: encrypted as one file · {parent}")
            else:
                kind = ("SecureCipher encrypted file" if path.lower().endswith(files.ENCRYPTED_SUFFIX)
                        else "File")
                self.drop.detail.setText(f"{kind} · {human_size(os.path.getsize(path))} · {parent}")
        else:
            n = len(paths) - len(folders)
            parts = [f"{n} file{'' if n == 1 else 's'}" if n else "",
                     f"{len(folders)} folder{'' if len(folders) == 1 else 's'}" if folders else ""]
            self.drop.title.setText(" and ".join(p for p in parts if p))
            names = ", ".join(os.path.basename(p) for p in paths[:3]) + ("…" if len(paths) > 3 else "")
            self.drop.detail.setText(f"{names} · {parent}")
        self.pack.setVisible(len(paths) > 1 and not folders)   # folders are always packed
        self.drop.browse.setText("Choose others…")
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
        if not self.paths:
            self._status("Choose a file first.", "error")
            return False
        if not all(os.path.exists(p) for p in self.paths):
            self._status("A selected file no longer exists.", "error")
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
        if all(p.lower().endswith(files.ENCRYPTED_SUFFIX) for p in self.paths) and not confirm(
                self, "Already encrypted?", "This looks already encrypted. Encrypt it again?"):
            return
        folders = [p for p in self.paths if os.path.isdir(p)]
        if self.path and not folders:
            dest = self._choose_dest(files.default_encrypted_name(self.path))
            if dest:
                self._start(files.encrypt_file, dest, "Encrypted")
        elif folders or self.pack.isChecked():
            first = os.path.abspath(self.paths[0])
            name = (os.path.basename(first) or "folder") if self.path else f"files-{time.strftime('%Y-%m-%d')}"
            dest = self._choose_dest(files.default_encrypted_name(
                os.path.join(os.path.dirname(first), name + ".zip")))
            if dest:
                self._start_pack(dest)
        else:
            self._start_batch(files.encrypt_file, list(self.paths), files.default_encrypted_name, "Encrypted")

    def decrypt(self):
        if not self._check():
            return
        if self.path and not os.path.isdir(self.path):
            dest = self._choose_dest(files.default_decrypted_name(self.path))
            if dest:
                self._start(files.decrypt_file, dest, "Decrypted")
            return
        try:
            sources = files.encrypted_files_in(self.paths)
        except OSError as e:
            return self._status(describe_error(e), "error")
        if not sources:
            return self._status(f"There are no {files.ENCRYPTED_SUFFIX} files in that folder.", "error")
        self._start_batch(files.decrypt_file, sources, files.default_decrypted_name, "Decrypted")

    def _begin(self, verb):
        """Show progress and return the callback that updates it."""
        self.progress.setValue(0)
        self.progress.show()
        self._status("Working…" if parse_raw_key(self.secret.text()) else "Deriving key from passphrase…")

        def on_progress(done, total):
            self.progress.setValue(100 if total == 0 else int(done * 100 / total))
            self._status(f"{verb.removesuffix('ed')}ing… {human_size(done * 1024)} of {human_size(total * 1024)}")
        return on_progress

    def _failed(self, e):
        self.progress.hide()
        self._status(describe_error(e), "error")

    def _start_pack(self, dest):
        paths, secret, delete = list(self.paths), self.secret.text(), self.delete_original.isChecked()

        def work(progress):
            packed = files.encrypt_many(paths, dest, secret, progress)
            if delete:
                files.delete_sources(packed, paths)
            return len(packed)

        def done(n):
            self.progress.setValue(100)
            msg = (f"Encrypted {n} file{'' if n == 1 else 's'} into {os.path.basename(dest)}"
                   + (" and removed the originals." if delete else "."))
            if delete:
                self.set_file(dest)
            self._status("✓ " + msg, "success")
            info(self, "Files encrypted", msg, f"Saved in {os.path.dirname(dest)}\n\nDecrypting it gives "
                 "back a .zip file with everything inside.")

        run_task(work, done, self._failed, self._begin("Encrypted"), busy_widgets=self._busy)

    def _start_batch(self, fn, sources, name_for, verb):
        """Encrypt or decrypt files one by one. One bad file doesn't stop the others."""
        secret, delete = self.secret.text(), self.delete_original.isChecked()

        def work(progress):
            total = sum(os.path.getsize(p) for p in sources)
            before, made, failed = 0, [], []
            for src in sources:
                size = os.path.getsize(src)
                dest = files.unique_name(name_for(src), os.path.exists)
                try:
                    fn(src, dest, secret, lambda d, _t: progress(min(before + d, total), total))
                    made.append(dest)
                    if delete:
                        os.remove(src)
                except (CryptoError, OSError) as e:
                    failed.append(f"{os.path.basename(src)}: {describe_error(e)}")
                before += size
            return made, failed

        def done(result):
            made, failed = result
            self.progress.setValue(100)
            msg = f"{verb} {len(made)} of {len(sources)} files."
            if failed:
                self._status(msg + " " + failed[0], "error")
                error(self, "Some files failed" if made else f"Nothing was {verb.lower()}", msg,
                      "\n".join(failed[:8]) + (f"\n…and {len(failed) - 8} more" if len(failed) > 8 else ""))
            else:
                self._status("✓ " + msg, "success")
                info(self, f"Files {verb.lower()}", msg, "Each one is saved next to its original.")
            if delete and made:
                status, role = self.status.text(), self.status.objectName()
                self.set_paths(made)
                self._status(status, role)

        run_task(work, done, self._failed, self._begin(verb), busy_widgets=self._busy)

    def _start(self, fn, dest, verb):
        src, secret, delete = self.path, self.secret.text(), self.delete_original.isChecked()

        def work(progress):
            fn(src, dest, secret, progress)
            if delete:
                os.remove(src)
            return dest

        def done(out):
            self.progress.setValue(100)
            msg = f"{verb} to {os.path.basename(out)}" + (" and removed the original." if delete else ".")
            self._status("✓ " + msg, "success")
            if delete:
                self.set_file(out)
                self._status("✓ " + msg, "success")
            info(self, f"File {verb.lower()}", msg, f"Saved in {os.path.dirname(out)}")

        run_task(work, done, self._failed, self._begin(verb), busy_widgets=self._busy)
