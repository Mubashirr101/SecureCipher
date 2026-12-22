"""End-to-end UI flows, run headless (QT_QPA_PLATFORM=offscreen)."""

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QCoreApplication, QThreadPool
from PySide6.QtWidgets import QApplication

from securecipher.core import rsa as core_rsa


@pytest.fixture(scope="session")
def qapp(tmp_path_factory):
    os.environ["SECURECIPHER_DATA_DIR"] = str(tmp_path_factory.mktemp("data"))
    QCoreApplication.setOrganizationName("SecureCipherTests")
    QCoreApplication.setApplicationName("SecureCipherTests")
    app = QApplication.instance() or QApplication([])
    from PySide6.QtCore import QSettings
    QSettings().clear()
    from securecipher.ui import theme
    theme.init_theme().apply()
    return app


@pytest.fixture
def dialogs(monkeypatch):
    """Record message boxes instead of showing them."""
    seen = []
    from securecipher.ui import widgets
    from securecipher.ui.pages import files_page, stego_page, text_page, vault_page
    for mod in (widgets, files_page, stego_page, text_page, vault_page):
        for name in ("info", "error", "warn"):
            if hasattr(mod, name):
                monkeypatch.setattr(mod, name, lambda *a, _n=name, **k: seen.append((_n, a[1], a[2])))
        if hasattr(mod, "confirm"):
            monkeypatch.setattr(mod, "confirm", lambda *a, **k: True)
        if hasattr(mod, "offer"):
            monkeypatch.setattr(mod, "offer", lambda *a, **k: seen.append(("offer", a[1], a[2])) and False)
        if hasattr(mod, "show_qr"):
            monkeypatch.setattr(mod, "show_qr", lambda *a, **k: seen.append(("qr", a[1], a[2])))
    return seen


@pytest.fixture
def window(qapp):
    from securecipher.ui.app import MainWindow
    w = MainWindow()
    w.resize(1240, 800)
    w.show()
    yield w
    w.close()


def settle(app, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if QThreadPool.globalInstance().activeThreadCount() == 0:
            app.processEvents()
            app.processEvents()
            return
        time.sleep(0.01)
    raise TimeoutError("background task did not finish")


# --------------------------------------------------------------------- general

def test_navigation_and_themes(qapp, window):
    from securecipher.ui import theme
    for name in ("light", "dark"):
        theme.theme.set(name)
        for i in range(6):
            window.go(i)
            qapp.processEvents()
            assert window.stack.currentIndex() == i
            assert window.nav.checkedId() == i
    settings = window.pages[5]
    theme.theme.set("light")
    assert settings.theme_choice.index() == 1


def test_home_cards_navigate(qapp, window):
    home = window.pages[0]
    home.navigate.emit(3)
    assert window.stack.currentIndex() == 3


# --------------------------------------------------------------------- text

def test_text_aes_roundtrip(qapp, window, dialogs):
    p = window.pages[1]
    p._gen_key()
    p.input.setPlainText("hello from the UI ✓")
    p.encrypt()
    settle(qapp)
    ct = p.output.toPlainText()
    assert ct.startswith("SC2:"), p.status.text()
    p._swap()
    assert p.input.toPlainText() == ct and not p.output.toPlainText()
    p.decrypt()
    settle(qapp)
    assert p.output.toPlainText() == "hello from the UI ✓"
    assert p.status.objectName() == "success"


def test_text_errors_are_shown_not_raised(qapp, window, dialogs):
    p = window.pages[1]
    p.secret.setText("short")
    p.input.setPlainText("x")
    p.encrypt()
    settle(qapp)
    assert p.status.objectName() == "error" and "8 characters" in p.status.text()
    p.secret.setText("a good passphrase")
    p.input.setPlainText("SC2:AAAA")
    p.decrypt()
    settle(qapp)
    assert p.status.objectName() == "error"
    p.input.clear()
    p.encrypt()
    assert "Type the text" in p.status.text()


def test_text_vigenere(qapp, window, dialogs):
    p = window.pages[1]
    p.method.set_index(2)
    p.vkey.setText("LEMON")
    p.input.setPlainText("Attack at dawn")
    p.encrypt()
    assert p.output.toPlainText() == "Lxfopv ef rnhr"
    p.vkey.setText("123")
    p.encrypt()
    assert p.status.objectName() == "error"


def test_text_rsa_signed(qapp, window, dialogs):
    p = window.pages[1]
    p.method.set_index(1)
    a_priv, a_pub = core_rsa.generate_keypair(2048)
    b_priv, b_pub = core_rsa.generate_keypair(2048)
    p.input.setPlainText("rsa msg")
    p.encrypt()
    assert "public key" in p.status.text()
    p.pub.key = core_rsa.load_public_key(b_pub)
    p.priv.key = core_rsa.load_private_key(a_priv)
    p.encrypt()
    settle(qapp)
    armored = p.output.toPlainText()
    assert armored.startswith(core_rsa.BEGIN)
    p._swap()
    p.priv.key = core_rsa.load_private_key(b_priv)
    p.pub.key = core_rsa.load_public_key(a_pub)
    p.decrypt()
    settle(qapp)
    assert p.output.toPlainText() == "rsa msg"
    assert "verified" in p.status.text()


def test_keypair_generation_writes_files(qapp, window, dialogs, monkeypatch, tmp_path):
    from securecipher.ui.pages import text_page
    p = window.pages[1]

    class FakeDlg:
        def __init__(self, parent):
            self.bits = type("S", (), {"value": lambda s: 2048})()
            self.pw = type("P", (), {"text": lambda s: "keypass123"})()

        def exec(self):
            return True
    monkeypatch.setattr(text_page, "KeyPairDialog", FakeDlg)
    monkeypatch.setattr(text_page.QFileDialog, "getExistingDirectory", lambda *a, **k: str(tmp_path))
    p._gen_pair()
    settle(qapp, 60)
    priv = (tmp_path / "private_key.pem").read_bytes()
    assert core_rsa.private_key_is_encrypted(priv)
    core_rsa.load_private_key(priv, "keypass123")
    core_rsa.load_public_key((tmp_path / "public_key.pem").read_bytes())
    assert dialogs[-1][:2] == ("offer", "Keys created")


# --------------------------------------------------------------------- files

def test_files_encrypt_decrypt(qapp, window, dialogs, monkeypatch, tmp_path):
    from securecipher.ui.pages import files_page
    p = window.pages[2]
    src = tmp_path / "report.pdf"
    src.write_bytes(os.urandom(3 * 1024 * 1024 + 5))
    p.encrypt()
    assert "Choose a file" in p.status.text()
    p.set_file(str(src))
    p.secret.setText("file passphrase 1")
    p.encrypt()
    settle(qapp)
    enc = tmp_path / "report.pdf.encrypted"
    assert enc.exists() and src.exists(), p.status.text()
    assert p.status.objectName() == "success"
    assert p.progress.value() == 100

    # decrypting next to the existing original must not overwrite it silently
    original = src.read_bytes()
    p.set_file(str(enc))
    chosen = tmp_path / "report (restored).pdf"
    monkeypatch.setattr(files_page.QFileDialog, "getSaveFileName", lambda *a, **k: (str(chosen), ""))
    p.decrypt()
    settle(qapp)
    assert chosen.read_bytes() == original

    # wrong key
    p.secret.setText("wrong passphrase")
    monkeypatch.setattr(files_page.QFileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path / "x"), ""))
    p.decrypt()
    settle(qapp)
    assert p.status.objectName() == "error" and "Wrong key" in p.status.text()
    assert not (tmp_path / "x").exists()

    # cancelling the save dialog does nothing
    monkeypatch.setattr(files_page.QFileDialog, "getSaveFileName", lambda *a, **k: ("", ""))
    p.secret.setText("file passphrase 1")
    p.decrypt()
    settle(qapp)


def test_files_delete_original_option(qapp, window, dialogs, tmp_path):
    p = window.pages[2]
    src = tmp_path / "notes.txt"
    src.write_text("delete me after")
    p.set_file(str(src))
    p.secret.setText("file passphrase 1")
    p.delete_original.setChecked(True)
    p.encrypt()
    settle(qapp)
    assert not src.exists() and (tmp_path / "notes.txt.encrypted").exists()
    assert p.path.endswith(".encrypted")
    p.delete_original.setChecked(False)


def test_files_several_and_folder(qapp, window, dialogs, tmp_path):
    p = window.pages[2]
    p.secret.setText("file passphrase 1")
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_text("A")
    b.write_text("B")
    # one by one
    p.set_paths([str(a), str(b)])
    assert not p.pack.isHidden() and "2 files" in p.drop.title.text()
    p.pack.setChecked(False)
    p.encrypt()
    settle(qapp)
    assert "Encrypted 2 of 2" in p.status.text(), p.status.text()
    # decrypt both, with one damaged: the good one still comes out, and nothing is overwritten
    (tmp_path / "b.txt.encrypted").write_bytes(b"SCF2 damaged")
    p.set_paths([str(tmp_path / "a.txt.encrypted"), str(tmp_path / "b.txt.encrypted")])
    p.decrypt()
    settle(qapp)
    assert (tmp_path / "a (2).txt").read_text() == "A"
    assert "Decrypted 1 of 2" in p.status.text() and p.status.objectName() == "error"
    # a folder becomes one file
    folder = tmp_path / "Docs"
    folder.mkdir()
    (folder / "c.txt").write_text("C")
    p.set_paths([str(folder)])
    assert p.pack.isHidden()
    p.delete_original.setChecked(True)
    p.encrypt()
    settle(qapp)
    p.delete_original.setChecked(False)
    p.pack.setChecked(True)
    assert (tmp_path / "Docs.zip.encrypted").exists() and not folder.exists(), p.status.text()
    assert "Encrypted 1 file into Docs.zip.encrypted" in p.status.text()


# --------------------------------------------------------------------- stego

def test_stego_flow(qapp, window, dialogs, monkeypatch, tmp_path):
    from securecipher.ui.pages import stego_page
    p = window.pages[3]
    img = tmp_path / "cat.jpg"
    Image.new("RGB", (200, 150), (120, 80, 40)).save(img)
    monkeypatch.setattr(stego_page.QFileDialog, "getOpenFileName", lambda *a, **k: (str(img), ""))
    p.cover.choose()
    assert p.cover.capacity > 1000
    p.message.setPlainText("meet at noon")
    p.hide_pw.setText("stego password")
    out = tmp_path / "cat_hidden"
    monkeypatch.setattr(stego_page.QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    p.hide_message()
    settle(qapp)
    assert (tmp_path / "cat_hidden.png").exists(), dialogs

    monkeypatch.setattr(stego_page.QFileDialog, "getOpenFileName",
                        lambda *a, **k: (str(tmp_path / "cat_hidden.png"), ""))
    p.secret_img.choose()
    p.reveal_message()
    settle(qapp)
    assert dialogs[-1][0] == "error" and "password" in dialogs[-1][2].lower()
    p.reveal_pw.setText("stego password")
    p.reveal_message()
    settle(qapp)
    assert p.output.toPlainText() == "meet at noon"


def test_stego_refuses_overwriting_cover(qapp, window, dialogs, monkeypatch, tmp_path):
    from securecipher.ui.pages import stego_page
    p = window.pages[3]
    img = tmp_path / "c.png"
    Image.new("RGB", (100, 100)).save(img)
    monkeypatch.setattr(stego_page.QFileDialog, "getOpenFileName", lambda *a, **k: (str(img), ""))
    p.cover.choose()
    p.message.setPlainText("x")
    monkeypatch.setattr(stego_page.QFileDialog, "getSaveFileName", lambda *a, **k: (str(img), ""))
    before = img.read_bytes()
    p.hide_message()
    settle(qapp)
    assert img.read_bytes() == before
    assert dialogs[-1][0] == "error"


# --------------------------------------------------------------------- vault

def test_vault_flow(qapp, window, dialogs):
    from securecipher.ui.pages import vault_page
    p = window.pages[4]
    a = p.auth
    a.new_user.setText("mubashir")
    a.new_pw.setText("short")
    a.new_pw2.setText("short")
    a.create()
    assert "at least" in a.create_msg.text()
    a.new_pw.setText("a strong master pw")
    a.new_pw2.setText("a different one!!")
    a.create()
    assert "match" in a.create_msg.text()
    a.new_pw2.setText("a strong master pw")
    a.create()
    settle(qapp)
    assert p.session is not None and p.stack.currentWidget() is p.view
    assert not a.new_pw.text()  # secrets cleared from the form

    v = p.view
    v.new_entry()
    v.save()
    assert dialogs[-1][0] == "error"  # empty site
    v.site.setText("github.com")
    v.username.setText("mubashir@example.com")
    v._generate()
    pw = v.password.text()
    assert len(pw) == 20
    v.notes.setPlainText("recovery codes in drawer")
    v.save()
    assert v.list.count() == 1 and not v.dirty
    v.new_entry()
    v.site.setText("amazon")
    v.password.setText("pw")
    v.save()
    assert v.list.count() == 2
    v.search.setText("git")
    assert v.list.count() == 1 and "1 shown" in v.count.text()
    v.search.clear()

    p.lock()
    assert p.session is None and v.list.count() == 0 and not v.password.text()

    a.user.setText("mubashir")
    for _ in range(3):
        a.pw.setText("wrong password!")
        a.unlock()
        settle(qapp)
    assert "Wait" in a.unlock_msg.text()
    a.locked_until = 0
    a.user.setText("Mubashir")
    a.pw.setText("a strong master pw")
    a.unlock()
    settle(qapp)
    assert p.session is not None
    entries = {e.site: e for e in p.session.entries()}
    assert entries["github.com"].password == pw
    assert entries["github.com"].notes == "recovery codes in drawer"

    # selecting and deleting
    v.list.setCurrentRow(1)
    assert v.current.site == "github.com"
    v.delete()
    assert v.list.count() == 1

    # auto-lock
    p.watcher.last -= 10_000
    p._check_idle()
    assert p.session is None


def test_vault_file_has_no_plaintext(qapp, window):
    from securecipher.paths import vault_path
    raw = open(vault_path(), "rb").read()
    assert b"amazon" not in raw and b"recovery" not in raw


# --------------------------------------------------------------------- clipboard

def test_clipboard_clears(qapp, window, monkeypatch):
    from PySide6.QtCore import QSettings
    from securecipher.ui import widgets
    QSettings().setValue("clipboard_clear_seconds", 1)
    widgets.copy_secret("s3cret", window)
    assert QApplication.clipboard().text() == "s3cret"
    end = time.time() + 3
    while time.time() < end and QApplication.clipboard().text():
        qapp.processEvents()
        time.sleep(0.05)
    assert QApplication.clipboard().text() == ""
    QSettings().setValue("clipboard_clear_seconds", 30)


def test_strength_and_generator():
    from securecipher.ui.widgets import generate_password, password_strength
    assert password_strength("password")[0] == 0
    assert password_strength("aaaaaaaaaaaaaaaa")[0] <= 1
    assert password_strength(generate_password())[0] == 4


def test_vault_backup_buttons(qapp, window, dialogs, monkeypatch, tmp_path):
    """Export, merge-import and restore from the vault screens, with the file dialogs stubbed."""
    import json
    from pathlib import Path
    from securecipher.core import keys
    from securecipher.ui.pages import vault_page
    p = window.pages[4]
    a, v = p.auth, p.view
    a.new_user.setText("backup-user")
    a.new_pw.setText("backup master pw")
    a.new_pw2.setText("backup master pw")
    a.create()
    settle(qapp)
    v.new_entry()
    v.site.setText("example.org")
    v.password.setText("s3cret")
    v.save()

    out = tmp_path / "backup.json"
    monkeypatch.setattr(vault_page.QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    v.export_backup()
    assert dialogs[-1][1] == "Backup saved"
    assert json.loads(out.read_text())["username"] == "backup-user" and "s3cret" not in out.read_text()

    # merge the phone-made fixture (real scrypt cost), twice: no duplicates the second time
    fixture = Path(__file__).parent / "fixtures" / "web_vault_backup.json"
    monkeypatch.setattr(vault_page.QFileDialog, "getOpenFileName", lambda *a, **k: (str(fixture), ""))
    monkeypatch.setattr(vault_page, "_ask_password", lambda *a: "fixture master password")
    monkeypatch.setattr(keys, "SCRYPT_N", 2 ** 17)
    v.import_backup()
    settle(qapp)
    assert dialogs[-1][1:] == ("Import complete", "Added 2 entries.")
    v.import_backup()
    settle(qapp)
    assert dialogs[-1][2] == "Added 0 entries; 2 were already here."
    assert v.list.count() == 3

    # restore the phone vault as its own account from the unlock screen
    p.lock(force=True)
    a.restore()
    settle(qapp)
    assert dialogs[-1][1] == "Vault restored" and a.user.text() == "Mubashir Phone"
    a.pw.setText("fixture master password")
    a.unlock()
    settle(qapp)
    assert {e.site for e in p.session.entries()} == {"github.com", "bank"}
    # restoring the same backup again is refused
    p.lock(force=True)
    a.restore()
    assert dialogs[-1][1] == "Not restored" and "already exists" in dialogs[-1][2]
    # a file that isn't a backup
    monkeypatch.setattr(vault_page.QFileDialog, "getOpenFileName", lambda *a, **k: (str(out.with_suffix(".txt")), ""))
    out.with_suffix(".txt").write_text("hello")
    a.restore()
    assert dialogs[-1][1] == "Can't open the backup"


def test_qr_codes(qapp, window, dialogs):
    from securecipher.ui import widgets
    img = widgets.qr_image("hello ✓")
    assert img.width() == img.height() and img.width() >= 200
    with pytest.raises(ValueError, match="too long"):
        widgets.qr_image("x" * (widgets.QR_MAX_BYTES + 1))
    widgets.qr_image("x" * widgets.QR_MAX_BYTES)       # the largest that fits
    with pytest.raises(ValueError):
        widgets.qr_image("")
    p = window.pages[1]
    p.secret.setText("")
    p._key_qr()
    assert not [d for d in dialogs if d[0] == "qr"]     # nothing to show yet
    p.secret.setText("k" * 44)
    p._key_qr()
    assert dialogs[-1] == ("qr", "Your key", "k" * 44)
    f = window.pages[2]
    f.secret.setText("file key")
    f._key_qr()
    assert dialogs[-1] == ("qr", "Your key", "file key")


def test_vault_csv_import(qapp, window, dialogs, monkeypatch, tmp_path):
    import shutil
    from pathlib import Path
    from securecipher.ui.pages import vault_page
    p = window.pages[4]
    a, v = p.auth, p.view
    a.new_user.setText("csv-user")
    a.new_pw.setText("csv master password")
    a.new_pw2.setText("csv master password")
    a.create()
    settle(qapp)
    csv_file = tmp_path / "bitwarden.csv"
    shutil.copy(Path(__file__).parent / "fixtures" / "csv" / "bitwarden.csv", csv_file)
    monkeypatch.setattr(vault_page.QFileDialog, "getOpenFileName", lambda *a, **k: (str(csv_file), ""))
    v.import_csv()
    settle(qapp)
    done = [d for d in dialogs if d[1] == "Import complete"][-1]
    assert done[2] == "Added 2 entries; skipped 1 without a username or password (notes, cards)."
    assert not csv_file.exists()            # confirmed deletion of the plaintext export
    assert {e.site for e in p.session.entries()} == {"Jira", "Netflix"}
    bad = tmp_path / "people.csv"
    bad.write_text("first,last\nAnn,Lee\n")
    monkeypatch.setattr(vault_page.QFileDialog, "getOpenFileName", lambda *a, **k: (str(bad), ""))
    v.import_csv()
    assert dialogs[-1][1] == "Not imported" and "no password column" in dialogs[-1][2]


def test_vault_health_check(qapp, window, dialogs):
    p = window.pages[4]
    a, v = p.auth, p.view
    a.new_user.setText("health-user")
    a.new_pw.setText("health master pw")
    a.new_pw2.setText("health master pw")
    a.create()
    settle(qapp)
    assert v.health_dialog().summary.text() == "Your vault is empty."
    for site, pw in (("a.com", "Xk9#mPq2$vL8&nR4"), ("b.com", "Xk9#mPq2$vL8&nR4"), ("c.com", "abc"),
                     ("d.com", "Zr7!tW3@hY6^bN1*")):
        v.new_entry()
        v.site.setText(site)
        v.password.setText(pw)
        v.save()
    dlg = v.health_dialog()
    assert dlg.summary.text().startswith("3 of 4 entries need attention: 1 weak, 2 reused.")
    texts = [dlg.list.item(i).text() for i in range(dlg.list.count())]
    assert any("c.com" in t and "Weak password" in t for t in texts)
    assert any("a.com" in t and "Same password as 1 other entry" in t for t in texts)
    target = next(dlg.list.item(i) for i in range(dlg.list.count()) if "c.com" in dlg.list.item(i).text())
    v.open_entry(target.data(0x0100))
    assert v.site.text() == "c.com"
