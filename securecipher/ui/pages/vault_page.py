"""Password vault: unlock screen and the vault itself."""

import os
import time

from PySide6.QtCore import QEvent, QObject, QSettings, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit,
    QListWidget, QListWidgetItem, QMenu, QPlainTextEdit, QStackedWidget, QTabWidget, QWidget,
)

from ...core import CryptoError, vault
from ...paths import vault_path
from ..widgets import (
    Card, Page, SecretField, StrengthMeter, button, confirm, copy_secret, describe_error, error,
    field, generate_password, hbox, info, label, run_task, toast, vbox,
)

AUTO_LOCK_MINUTES = 5
BACKUP_FILTER = "SecureCipher vault backup (*.json);;All files (*)"


def _ask_password(parent, title, text):
    """Masked password prompt; returns None if cancelled."""
    from PySide6.QtWidgets import QInputDialog
    pw, ok = QInputDialog.getText(parent, title, text, QLineEdit.Password)
    return pw if ok else None


def _read_backup(parent):
    """Let the user pick a backup file; returns a parsed vault.Backup or None."""
    path, _ = QFileDialog.getOpenFileName(parent, "Choose a vault backup", "", BACKUP_FILTER)
    if not path:
        return None
    try:
        with open(path, "rb") as f:
            return vault.Backup.parse(f.read(vault.MAX_BACKUP_BYTES + 1))
    except OSError as e:
        error(parent, "Can't open the backup", describe_error(e))
    except CryptoError as e:
        error(parent, "Can't open the backup", str(e))
    return None


class ActivityWatcher(QObject):
    """Application-wide event filter that records the last user activity."""

    def __init__(self):
        super().__init__()
        self.last = time.monotonic()

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.KeyPress, QEvent.MouseButtonPress, QEvent.Wheel):
            self.last = time.monotonic()
        return False


class AuthView(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.failures = 0
        self.locked_until = 0.0

        tabs = QTabWidget()
        # --- unlock
        self.user = QLineEdit()
        self.user.setPlaceholderText("Username")
        self.pw = SecretField("Master password", copy=False)
        self.pw.edit.returnPressed.connect(self.unlock)
        self.user.returnPressed.connect(self.pw.edit.setFocus)
        self.unlock_btn = button("Unlock", "primary", self.unlock)
        self.unlock_msg = label("", "error", wrap=True)
        w1 = QWidget()
        w1.setLayout(vbox(field("Username", self.user), field("Master password", self.pw),
                          self.unlock_msg, hbox(self.unlock_btn, None), None, spacing=12, margins=(0, 14, 0, 0)))
        tabs.addTab(w1, "Unlock")

        # --- create
        self.new_user = QLineEdit()
        self.new_user.setPlaceholderText("Choose a username")
        self.new_pw = SecretField(f"At least {vault.MIN_MASTER_LEN} characters", copy=False)
        self.new_pw2 = SecretField("Repeat the master password", copy=False)
        self.meter = StrengthMeter()
        self.new_pw.textChanged.connect(self.meter.update_for)
        self.new_pw2.edit.returnPressed.connect(self.create)
        self.create_btn = button("Create vault", "primary", self.create)
        self.create_msg = label("", "error", wrap=True)
        w2 = QWidget()
        w2.setLayout(vbox(field("Username", self.new_user),
                          field("Master password", vbox(self.new_pw, self.meter, spacing=6)),
                          field("Confirm master password", self.new_pw2),
                          label("⚠  There is no password reset. Your master password is the only way "
                                "to decrypt the vault; if you forget it, the passwords inside are lost.",
                                "warning", wrap=True),
                          self.create_msg, hbox(self.create_btn, None), None, spacing=12, margins=(0, 14, 0, 0)))
        tabs.addTab(w2, "Create a vault")

        card = Card("Password vault", "Your passwords are encrypted with a key derived from your master "
                                      "password and stored only on this computer.")
        card.setFixedWidth(460)
        card.add(tabs)
        self.restore_btn = button("Restore from a backup…", "ghost", self.restore,
                                  tooltip="Add a vault exported from SecureCipher on a phone or another computer")
        card.add(hbox(None, self.restore_btn, None))
        self.setLayout(vbox(20, hbox(None, card, None), None))

    def _busy(self, on):
        for w in (self.unlock_btn, self.create_btn):
            w.setEnabled(not on)

    def restore(self):
        b = _read_backup(self)
        if b is None:
            return
        store = self.page.store
        if store.user_exists(b.username):
            return error(self, "Not restored",
                         f"A vault named “{b.username}” already exists on this computer. Unlock it and "
                         "use More → Import entries from a backup to add the backup's passwords to it.")
        pw = _ask_password(self, "Restore backup",
                           f"Enter the master password of “{b.username}” (the one used where the backup was made):")
        if pw is None:
            return

        def done(n):
            self.user.setText(b.username)
            self.pw.edit.setFocus()
            info(self, "Vault restored",
                 f"Restored “{b.username}” with {n} entr{'y' if n == 1 else 'ies'}. "
                 "Unlock it with the same master password.")

        run_task(lambda: store.restore_backup(b, pw), done,
                 lambda e: error(self, "Not restored", describe_error(e)),
                 busy_widgets=(self.unlock_btn, self.create_btn, self.restore_btn))

    def unlock(self):
        remaining = self.locked_until - time.monotonic()
        if remaining > 0:
            self.unlock_msg.setText(f"Too many attempts. Try again in {int(remaining) + 1} s.")
            return
        user, pw = self.user.text().strip(), self.pw.text()
        if not user or not pw:
            self.unlock_msg.setText("Enter your username and master password.")
            return
        self.unlock_msg.setText("Unlocking…")
        self.unlock_msg.setObjectName("muted")
        self.unlock_msg.setStyle(self.unlock_msg.style())
        store = self.page.store

        def failed(e):
            self.failures += 1
            msg = describe_error(e)
            if self.failures >= 3:
                delay = min(2 ** (self.failures - 2), 60)
                self.locked_until = time.monotonic() + delay
                msg += f" Wait {delay} s before trying again."
            self.unlock_msg.setObjectName("error")
            self.unlock_msg.setStyle(self.unlock_msg.style())
            self.unlock_msg.setText(msg)
            self.pw.clear()
            self.pw.edit.setFocus()

        run_task(lambda: store.login(user, pw), self._opened, failed,
                 busy_widgets=(self.unlock_btn, self.create_btn))

    def create(self):
        user, pw, pw2 = self.new_user.text().strip(), self.new_pw.text(), self.new_pw2.text()
        try:
            if not user:
                raise CryptoError("Choose a username.")
            vault.check_master_password(pw)
            if pw != pw2:
                raise CryptoError("The two master passwords don't match.")
            if self.page.store.user_exists(user):
                raise CryptoError("That username already exists on this computer.")
        except CryptoError as e:
            self.create_msg.setText(str(e))
            return
        self.create_msg.setText("")
        store = self.page.store
        run_task(lambda: store.create_user(user, pw), self._opened,
                 lambda e: self.create_msg.setText(describe_error(e)),
                 busy_widgets=(self.unlock_btn, self.create_btn))

    def _opened(self, session):
        self.failures = 0
        for w in (self.user, self.new_user):
            w.clear()
        for w in (self.pw, self.new_pw, self.new_pw2):
            w.clear()
        self.unlock_msg.setText("")
        self.page.open_session(session)


class VaultView(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.session = None
        self.current = None  # Entry being shown, None for a new one
        self.dirty = False

        self.who = label("", "cardTitle")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh_list)
        more = button("More ▾", "ghost")
        menu = QMenu(more)
        menu.addAction("Export backup…", self.export_backup)
        menu.addAction("Import entries from a backup…", self.import_backup)
        menu.addAction("Import from another password manager (CSV)…", self.import_csv)
        menu.addAction("Check password health…", self.check_health)
        menu.addSeparator()
        menu.addAction("Change master password…", self.change_master)
        menu.addAction("Import from SecureCipher 1.x…", self.import_v1)
        menu.addSeparator()
        menu.addAction("Delete this vault account…", self.delete_account)
        more.setMenu(menu)
        top = hbox(self.who, None, more, button("Lock", slot=self.page.lock, tooltip="Lock the vault now"),
                   spacing=10)

        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._select)
        self.count = label("", "hint")
        left = Card()
        left.setMinimumWidth(280)
        left.add(hbox(self.search, button("+ New", "primary", self.new_entry)))
        left.add(self.list)
        left.add(self.count)

        # detail form
        self.site = QLineEdit()
        self.site.setPlaceholderText("e.g. github.com")
        self.username = QLineEdit()
        self.username.setPlaceholderText("Username or email")
        self.password = SecretField("Password")
        self.meter = StrengthMeter()
        self.password.textChanged.connect(self.meter.update_for)
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Notes (also encrypted)")
        self.notes.setMaximumHeight(110)
        for w in (self.site, self.username):
            w.textEdited.connect(self._mark_dirty)
        self.password.edit.textEdited.connect(self._mark_dirty)
        self.notes.textChanged.connect(lambda: self.notes.hasFocus() and self._mark_dirty())
        self.copy_user = button("Copy", "ghost", lambda: self.username.text() and
                                copy_secret(self.username.text(), self, "Username copied"))
        self.save_btn = button("Save", "primary", self.save)
        self.delete_btn = button("Delete", "danger", self.delete)
        self.detail_title = label("", "cardTitle")
        self.updated = label("", "hint")

        form = QFormLayout()
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.addRow(label("Website / app", "fieldLabel"), self.site)
        form.addRow(label("Username", "fieldLabel"), hbox(self.username, self.copy_user))
        form.addRow(label("Password", "fieldLabel"),
                    hbox(self.password, button("Generate", "ghost", self._generate,
                                               "Fill in a strong random password")))
        form.addRow(QWidget(), self.meter)
        form.addRow(label("Notes", "fieldLabel"), self.notes)
        self.detail = Card()
        self.detail.add(hbox(self.detail_title, None, self.updated))
        self.detail.add(form)
        self.detail.body.addStretch(1)
        self.detail.add(hbox(self.save_btn, None, self.delete_btn))
        self.empty = Card()
        self.empty.add(vbox(None, label("Select an entry, or click + New to add one.", "muted"), None))
        self.right = QStackedWidget()
        self.right.addWidget(self.empty)
        self.right.addWidget(self.detail)

        row = QHBoxLayout()
        row.setSpacing(18)
        row.addWidget(left, 2)
        row.addWidget(self.right, 3)
        self.setLayout(vbox(top, row, spacing=14))

    # ---------------------------------------------------------- data
    def load(self, session):
        self.session = session
        self.who.setText(f"{session.username}'s vault")
        self.current = None
        self.dirty = False
        self.search.clear()
        self.refresh_list()
        self.right.setCurrentWidget(self.empty)

    def clear(self):
        self.session = None
        self.current = None
        self.dirty = False
        self.list.clear()
        for w in (self.site, self.username, self.password, self.search):
            w.clear()
        self.notes.clear()
        self.right.setCurrentWidget(self.empty)

    def refresh_list(self, *_ , select_id=None):
        if not self.session:
            return
        q = self.search.text().strip().lower()
        try:
            entries = self.session.entries()
        except CryptoError as e:
            return error(self, "Vault", str(e))
        self.list.blockSignals(True)
        self.list.clear()
        shown = 0
        for e in entries:
            if q and q not in e.site.lower() and q not in e.username.lower():
                continue
            it = QListWidgetItem(f"{e.site}\n{e.username}" if e.username else e.site)
            it.setData(Qt.UserRole, e)
            self.list.addItem(it)
            shown += 1
            if select_id is not None and e.id == select_id:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)
        total = len(entries)
        self.count.setText(f"{total} entr{'y' if total == 1 else 'ies'}" +
                           (f" · {shown} shown" if q else ""))

    def _mark_dirty(self, *_):
        self.dirty = True

    def _confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        return confirm(self, "Unsaved changes", "Discard the changes to this entry?", yes="Discard", danger=True)

    def _select(self, item, previous):
        if item is None:
            return
        if not self._confirm_discard():
            self.list.blockSignals(True)
            self.list.setCurrentItem(previous)
            self.list.blockSignals(False)
            return
        self.show_entry(item.data(Qt.UserRole))

    def show_entry(self, e):
        self.current = e
        self.site.setText(e.site if e else "")
        self.username.setText(e.username if e else "")
        self.password.setText(e.password if e else "")
        self.password.reveal(False)
        self.notes.setPlainText(e.notes if e else "")
        self.detail_title.setText(e.site if e else "New entry")
        self.updated.setText(time.strftime("Updated %d %b %Y", time.localtime(e.updated)) if e and e.updated else "")
        self.delete_btn.setVisible(e is not None)
        self.dirty = False
        self.right.setCurrentWidget(self.detail)

    def new_entry(self):
        if not self._confirm_discard():
            return
        self.list.clearSelection()
        self.list.setCurrentItem(None)
        self.show_entry(None)
        self.site.setFocus()

    def _generate(self):
        if self.password.text() and not confirm(self, "Replace password?",
                                                "Replace the current password with a new random one?",
                                                yes="Replace"):
            return
        self.password.setText(generate_password())
        self.password.reveal(True)
        self.dirty = True

    def save(self):
        e = self.current or vault.Entry(None, "", "", "")
        e.site, e.username = self.site.text().strip(), self.username.text().strip()
        e.password, e.notes = self.password.text(), self.notes.toPlainText()
        try:
            saved = self.session.save(e)
        except CryptoError as ex:
            return error(self, "Can't save", str(ex))
        self.dirty = False
        self.refresh_list(select_id=saved.id)
        self.show_entry(saved)
        toast(self, "Saved")

    def delete(self):
        if not self.current:
            return
        if not confirm(self, "Delete entry", f"Delete “{self.current.site}” permanently?",
                       yes="Delete", danger=True):
            return
        self.session.delete(self.current.id)
        self.dirty = False
        self.current = None
        self.refresh_list()
        self.right.setCurrentWidget(self.empty)

    # ---------------------------------------------------------- backups
    def export_backup(self):
        name = f"securecipher-vault-{self.session.username}-{time.strftime('%Y-%m-%d')}.json"
        name = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
        path, _ = QFileDialog.getSaveFileName(self, "Export vault backup", name, BACKUP_FILTER)
        if not path:
            return
        tmp = path + ".tmp"
        try:
            data = self.session.export_backup()
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(data)
            os.replace(tmp, path)
        except (OSError, CryptoError) as e:
            try:
                os.remove(tmp)
            except OSError:
                pass
            return error(self, "Backup not saved", describe_error(e))
        info(self, "Backup saved",
             "The backup is encrypted with your master password. Keep a copy somewhere other than this "
             "computer. To use your passwords on your phone, open SecureCipher there and choose "
             "Restore from a backup (or More → Import entries if you already have a vault there).")

    def import_backup(self):
        b = _read_backup(self)
        if b is None:
            return
        pw = _ask_password(self, "Import entries",
                           f"Enter the master password of the backup “{b.username}”:")
        if pw is None:
            return
        session = self.session

        def done(result):
            added, skipped = result
            self.refresh_list()
            info(self, "Import complete",
                 f"Added {added} entr{'y' if added == 1 else 'ies'}"
                 + (f"; {skipped} {'was' if skipped == 1 else 'were'} already here." if skipped else "."))

        run_task(lambda: session.import_backup(b, pw), done,
                 lambda e: error(self, "Import failed", describe_error(e)))

    def import_csv(self):
        from ...core.importers import MAX_CSV_BYTES, parse_password_csv
        if not confirm(self, "Import from another password manager",
                       "In the other app (Chrome, Firefox, Bitwarden, 1Password, LastPass, KeePass, "
                       "Proton Pass…), export your passwords as a CSV file, then choose it here.\n\n"
                       "That file holds every password unencrypted: delete it once the import is done.",
                       yes="Choose the CSV file…"):
            return
        path, _ = QFileDialog.getOpenFileName(self, "Choose the exported CSV file", "",
                                              "CSV file (*.csv);;All files (*)")
        if not path:
            return
        try:
            with open(path, "rb") as f:
                raw = f.read(MAX_CSV_BYTES + 1)
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                text = raw.decode("cp1252", errors="replace")
            entries, empty = parse_password_csv(text)
        except OSError as e:
            return error(self, "Can't open the file", describe_error(e))
        except CryptoError as e:
            return error(self, "Not imported", str(e))
        session = self.session

        def done(result):
            added, dupes = result
            self.refresh_list()
            msg = f"Added {added} entr{'y' if added == 1 else 'ies'}"
            if dupes:
                msg += f"; {dupes} {'was' if dupes == 1 else 'were'} already here"
            if empty:
                msg += f"; skipped {empty} without a username or password (notes, cards)"
            info(self, "Import complete", msg + ".")
            if confirm(self, "Delete the CSV file?",
                       f"{path}\n\nholds your passwords unencrypted. Delete it now? "
                       "(Also empty the recycle bin, and delete any other copies.)",
                       yes="Delete it", danger=True):
                try:
                    os.remove(path)
                    toast(self, "CSV file deleted")
                except OSError as e:
                    error(self, "Not deleted", describe_error(e))

        run_task(lambda: session.add_entries(entries), done,
                 lambda e: error(self, "Import failed", describe_error(e)))

    # ---------------------------------------------------------- health
    def health_dialog(self):
        """Build the password health report dialog (not shown)."""
        from ...core.health import OLD_AFTER_DAYS, health_report
        entries = self.session.entries()
        r = health_report(entries)
        by_id = {e.id: e for e in entries}
        reuse_count = {i: len(g) for g in r["reused"] for i in g}
        words = {"weak": "Weak password", "old": f"Not changed in over {OLD_AFTER_DAYS // 365} year",
                 "empty": "No password"}

        dlg = QDialog(self)
        dlg.setWindowTitle("Password health")
        dlg.setMinimumSize(520, 420)
        n_reused = sum(len(g) for g in r["reused"])
        if not entries:
            summary = "Your vault is empty."
        elif not r["issues"]:
            summary = f"✓ All {len(entries)} passwords look good: none are weak, reused or old."
        else:
            parts = [f"{len(r['weak'])} weak" if r["weak"] else "",
                     f"{n_reused} reused" if n_reused else "",
                     f"{len(r['old'])} older than a year" if r["old"] else "",
                     f"{len(r['empty'])} empty" if r["empty"] else ""]
            summary = (f"{len(r['issues'])} of {len(entries)} entries need attention: "
                       + ", ".join(p for p in parts if p) + ".\nDouble-click one to open it, then use "
                       "Generate for a new password (and change it on the website too).")
        dlg.summary = label(summary, "", wrap=True)
        dlg.list = QListWidget()
        order = sorted(r["issues"], key=lambda i: (-len(r["issues"][i]), by_id[i].site.lower()))
        for i in order:
            e = by_id[i]
            why = [f"Same password as {reuse_count[i] - 1} other entr{'y' if reuse_count[i] == 2 else 'ies'}"
                   if k == "reused" else words[k] for k in r["issues"][i]]
            it = QListWidgetItem(f"{e.site}{' · ' + e.username if e.username else ''}\n   " + " · ".join(why))
            it.setData(Qt.UserRole, i)
            dlg.list.addItem(it)
        dlg.list.setVisible(bool(order))
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(dlg.reject)
        dlg.chosen = None

        def open_item(item):
            dlg.chosen = item.data(Qt.UserRole)
            dlg.accept()

        dlg.list.itemDoubleClicked.connect(open_item)
        dlg.setLayout(vbox(dlg.summary, dlg.list, bb, spacing=12, margins=(20, 20, 20, 20)))
        dlg.report = r
        return dlg

    def check_health(self):
        dlg = self.health_dialog()
        if dlg.exec() and dlg.chosen is not None:
            self.open_entry(dlg.chosen)

    def open_entry(self, entry_id):
        if not self._confirm_discard():
            return
        self.search.clear()
        self.refresh_list(select_id=entry_id)
        item = self.list.currentItem()
        if item is not None:
            self.show_entry(item.data(Qt.UserRole))

    # ---------------------------------------------------------- account
    def change_master(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Change master password")
        dlg.setMinimumWidth(420)
        old, new, new2 = SecretField("Current master password", copy=False), \
            SecretField(f"New, at least {vault.MIN_MASTER_LEN} characters", copy=False), \
            SecretField("Repeat new password", copy=False)
        meter = StrengthMeter()
        new.textChanged.connect(meter.update_for)
        msg = label("", "error", wrap=True)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Change")
        bb.button(QDialogButtonBox.Ok).setProperty("variant", "primary")
        bb.rejected.connect(dlg.reject)

        def go():
            if new.text() != new2.text():
                return msg.setText("The new passwords don't match.")
            try:
                self.page.store.change_master_password(self.session, old.text(), new.text())
            except CryptoError as e:
                return msg.setText(str(e))
            dlg.accept()
            info(self, "Master password changed", "Use the new master password from now on.")
        bb.accepted.connect(go)
        dlg.setLayout(vbox(old, new, meter, new2, msg, bb, spacing=10, margins=(20, 20, 20, 20)))
        dlg.exec()

    def import_v1(self):
        info(self, "Import from SecureCipher 1.x",
             "Choose the old password_manager.db, then the secret.key from the same folder. "
             "The old files are only read, never changed.")
        db, _ = QFileDialog.getOpenFileName(self, "Old vault: password_manager.db", "",
                                            "Database (*.db);;All files (*)")
        if not db:
            return
        key, _ = QFileDialog.getOpenFileName(self, "Old key file: secret.key", "",
                                             "Key file (*.key);;All files (*)")
        if not key:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Old account")
        u = QLineEdit()
        p = SecretField("Old password", copy=False)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        dlg.setLayout(vbox(label("Username and password of the account in SecureCipher 1.x:", "muted", wrap=True),
                           field("Username", u), field("Password", p), bb, spacing=10, margins=(20, 20, 20, 20)))
        if not dlg.exec():
            return
        try:
            n = vault.import_v1(self.session, db, key, u.text(), p.text())
        except CryptoError as e:
            return error(self, "Import failed", str(e))
        self.refresh_list()
        info(self, "Import complete", f"Imported {n} entr{'y' if n == 1 else 'ies'}.",
             "Once you've checked them, consider deleting the old password_manager.db and secret.key: "
             "1.x stored them unprotected.")

    def delete_account(self):
        from PySide6.QtWidgets import QInputDialog
        if not confirm(self, "Delete vault account",
                       f"Permanently delete the account “{self.session.username}” and ALL its "
                       "saved passwords? This cannot be undone.", yes="Delete everything", danger=True):
            return
        pw, ok = QInputDialog.getText(self, "Confirm", "Enter your master password to confirm:",
                                      QLineEdit.Password)
        if not ok:
            return
        try:
            self.page.store.delete_user(self.session, pw)
        except CryptoError as e:
            return error(self, "Not deleted", str(e))
        self.page.lock(force=True)
        info(self, "Account deleted", "The vault account and its entries were deleted.")


class VaultPage(Page):
    def __init__(self):
        super().__init__("Password vault",
                         "Store your passwords encrypted on this computer. The vault locks itself "
                         "after a few minutes of inactivity.")
        self._store = None
        self.session = None
        self.auth = AuthView(self)
        self.view = VaultView(self)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.auth)
        self.stack.addWidget(self.view)
        self.content.addWidget(self.stack, 1)

        self.watcher = ActivityWatcher()
        QApplication.instance().installEventFilter(self.watcher)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._check_idle)
        self.timer.start(5000)

    @property
    def store(self):
        if self._store is None:
            self._store = vault.VaultStore(vault_path())
        return self._store

    def open_session(self, session):
        self.session = session
        self.watcher.last = time.monotonic()
        self.view.load(session)
        self.stack.setCurrentWidget(self.view)

    def lock(self, *_, force=False):
        if self.session is None:
            return
        if not force and self.view.dirty and not confirm(
                self, "Unsaved changes", "Lock the vault and discard unsaved changes?", yes="Lock", danger=True):
            return
        self.session.lock()
        self.session = None
        self.view.clear()
        self.stack.setCurrentWidget(self.auth)

    def _check_idle(self):
        if self.session is None:
            return
        minutes = int(QSettings().value("auto_lock_minutes", AUTO_LOCK_MINUTES))
        if minutes > 0 and time.monotonic() - self.watcher.last > minutes * 60:
            self.lock(force=True)
            toast(self, "Vault locked after inactivity")

    def shutdown(self):
        if self.session:
            self.session.lock()
        if self._store:
            self._store.close()
