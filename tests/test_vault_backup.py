"""Vault backups: shared by the desktop app and the phone/web app."""
import base64
import json
from pathlib import Path

import pytest

from securecipher.core import CryptoError, keys, vault

FIXTURES = Path(__file__).parent / "fixtures"
MASTER = "correct horse battery staple"


def _vault(tmp_path, name, user="Mubashir"):
    store = vault.VaultStore(str(tmp_path / name))
    s = store.create_user(user, MASTER)
    s.save(vault.Entry(None, "github.com", "mubashir", "gh-pass-ü✓", "2FA in drawer"))
    s.save(vault.Entry(None, "bank", "", "1234-secret", ""))
    return store, s


def _rows(session):
    return sorted((e.site, e.username, e.password, e.notes) for e in session.entries())


def test_export_restore_on_another_computer(tmp_path):
    _, s = _vault(tmp_path, "pc.db")
    raw = s.export_backup()
    j = json.loads(raw)
    assert j["format"] == "securecipher-vault-backup" and len(j["entries"]) == 2
    assert "gh-pass" not in raw and "github" not in raw  # still encrypted

    other = vault.VaultStore(str(tmp_path / "laptop.db"))
    assert other.restore_backup(vault.Backup.parse(raw), MASTER) == 2
    restored = other.login("mubashir", MASTER)  # same master password, case-insensitive name
    assert _rows(restored) == _rows(s)
    # restored entries are fully usable
    restored.save(vault.Entry(None, "new", "x", "y"))
    assert len(other.login("Mubashir", MASTER).entries()) == 3


def test_restore_refuses_existing_name_and_wrong_password(tmp_path):
    store, s = _vault(tmp_path, "pc.db")
    b = vault.Backup.parse(s.export_backup())
    with pytest.raises(CryptoError, match="already exists"):
        store.restore_backup(b, MASTER)
    with pytest.raises(CryptoError, match="Wrong master password"):
        vault.VaultStore(str(tmp_path / "x.db")).restore_backup(b, "not the password")


def test_import_merges_without_duplicates(tmp_path):
    _, phone = _vault(tmp_path, "phone.db", user="phone")
    phone.save(vault.Entry(None, "email", "me@example.com", "mail-pass", ""))
    backup = vault.Backup.parse(phone.export_backup())

    pc_store = vault.VaultStore(str(tmp_path / "pc.db"))
    pc = pc_store.create_user("pc", "a different master pw")
    pc.save(vault.Entry(None, "GitHub.com", "mubashir", "gh-pass-ü✓", "2FA in drawer"))  # same entry
    assert pc.import_backup(backup, MASTER) == (2, 1)
    assert pc.import_backup(backup, MASTER) == (0, 3)  # importing again adds nothing
    assert len(pc.entries()) == 3
    with pytest.raises(CryptoError, match="Wrong master password"):
        pc.import_backup(backup, "a different master pw")


def test_tampered_or_foreign_files_are_rejected(tmp_path):
    _, s = _vault(tmp_path, "pc.db")
    j = json.loads(s.export_backup())
    # swap two entries' ciphertexts: each is bound to its own id
    j["entries"][0]["blob"], j["entries"][1]["blob"] = j["entries"][1]["blob"], j["entries"][0]["blob"]
    with pytest.raises(CryptoError, match="damaged or was modified"):
        vault.Backup.parse(json.dumps(j)).unlock(MASTER)
    # renaming the account breaks the wrapped key
    j = json.loads(s.export_backup())
    j["username"] = "someone else"
    with pytest.raises(CryptoError):
        vault.Backup.parse(json.dumps(j)).unlock(MASTER)
    for bad in (b"not json", b"{}", b'{"format":"other"}', b"[1,2]"):
        with pytest.raises(CryptoError, match="isn't a SecureCipher vault backup"):
            vault.Backup.parse(bad)
    j = json.loads(s.export_backup())
    j["version"] = 2
    with pytest.raises(CryptoError, match="newer version"):
        vault.Backup.parse(json.dumps(j))
    j = json.loads(s.export_backup())
    j["salt"] = "***"
    with pytest.raises(CryptoError, match="damaged"):
        vault.Backup.parse(json.dumps(j))


def test_reads_backup_made_by_the_phone_app(tmp_path, monkeypatch):
    """tests/fixtures/web_vault_backup.json was exported by the web app (web/tests/e2e.cjs)."""
    monkeypatch.setattr(keys, "SCRYPT_N", 2 ** 17)  # real cost: the fixture was made with it
    raw = (FIXTURES / "web_vault_backup.json").read_bytes()
    b = vault.Backup.parse(raw)
    store = vault.VaultStore(str(tmp_path / "pc.db"))
    assert store.restore_backup(b, "fixture master password") == 2
    s = store.login(b.username, "fixture master password")
    assert ("github.com", "mubashir", "Ph0ne-made ✓ password", "2FA codes in the drawer") in _rows(s)


def test_health_report():
    from types import SimpleNamespace as E
    from securecipher.core.health import health_report
    now = 1_800_000_000
    entries = [E(id=1, password="hunter2", updated=now), E(id=2, password="Xk9#mPq2$vL8&nR4", updated=now),
               E(id=3, password="Xk9#mPq2$vL8&nR4", updated=now), E(id=4, password="", updated=now),
               E(id=5, password="Zr7!tW3@hY6^bN1*", updated=now - 400 * 86400),
               E(id=6, password="password", updated=now)]
    r = health_report(entries, now)
    assert r["weak"] == [1, 6]
    assert r["reused"] == [[2, 3]]
    assert r["old"] == [5]
    assert r["empty"] == [4]
    assert r["issues"] == {1: ["weak"], 6: ["weak"], 2: ["reused"], 3: ["reused"], 5: ["old"], 4: ["empty"]}
    assert health_report([], now)["issues"] == {}
