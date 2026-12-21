"""Password vault.

Key hierarchy (nothing secret is stored on disk in the clear):

  master password --scrypt(salt)--> 64 bytes
      first 32 bytes:  auth key   -> SHA-256 stored, used only to check the password
      last 32 bytes:   wrap key   -> AES-GCM-decrypts the random vault key
  vault key (random, 32 bytes) -> AES-GCM-encrypts every entry (site, username,
  password, notes), bound to the user id and entry id.

So the database file alone reveals nothing but usernames and entry counts,
and changing the master password only re-wraps the vault key.
"""

import base64
import hashlib
import hmac
import json
import os
import sqlite3
import threading
import time
from functools import wraps

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import CryptoError
from .keys import derive_key, new_salt

MIN_MASTER_LEN = 10
SCHEMA_VERSION = 2
BACKUP_FORMAT = "securecipher-vault-backup"
BACKUP_VERSION = 1
MAX_BACKUP_BYTES = 64 * 1024 * 1024

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY,
    username    TEXT NOT NULL UNIQUE COLLATE NOCASE,
    salt        BLOB NOT NULL,
    auth_hash   BLOB NOT NULL,
    wrapped_key BLOB NOT NULL,
    created     INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS entries (
    id      INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    blob    BLOB NOT NULL,
    updated INTEGER NOT NULL
);
"""


class Entry:
    __slots__ = ("id", "site", "username", "password", "notes", "updated")

    def __init__(self, id, site, username, password, notes="", updated=0):
        self.id, self.site, self.username = id, site, username
        self.password, self.notes, self.updated = password, notes, updated


def _split(master: str, salt: bytes):
    k = derive_key(master, salt, length=64)
    return k[:32], k[32:]


def _seal(key: bytes, data: bytes, aad: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, aad)


def _open(key: bytes, blob: bytes, aad: bytes) -> bytes:
    return AESGCM(key).decrypt(blob[:12], blob[12:], aad)


def check_master_password(password: str) -> None:
    if len(password) < MIN_MASTER_LEN:
        raise CryptoError(f"The master password must be at least {MIN_MASTER_LEN} characters.")
    if password.strip() != password:
        raise CryptoError("The master password must not start or end with a space.")


def _locked(fn):
    """Serialize database access: slow key derivation runs on a worker thread."""
    @wraps(fn)
    def wrapper(self, *a, **k):
        store = self if isinstance(self, VaultStore) else self.store
        with store.lock:
            return fn(self, *a, **k)
    return wrapper


class VaultStore:
    """The vault database. One file can hold several local accounts."""

    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(_SCHEMA)
        self.db.execute("INSERT OR IGNORE INTO meta VALUES ('schema', ?)", (str(SCHEMA_VERSION),))
        self.db.commit()
        _restrict_permissions(path)

    @_locked
    def close(self):
        self.db.close()

    @_locked
    def user_exists(self, username: str) -> bool:
        return self.db.execute("SELECT 1 FROM users WHERE username=?",
                               (username.strip(),)).fetchone() is not None

    @_locked
    def create_user(self, username: str, master: str) -> "Session":
        username = username.strip()
        if not username:
            raise CryptoError("Enter a username.")
        check_master_password(master)
        if self.user_exists(username):
            raise CryptoError("That username is already taken on this computer.")
        salt = new_salt()
        auth, wrap = _split(master, salt)
        vault_key = os.urandom(32)
        wrapped = _seal(wrap, vault_key, b"vault-key:" + username.lower().encode())
        cur = self.db.execute(
            "INSERT INTO users (username, salt, auth_hash, wrapped_key, created) VALUES (?,?,?,?,?)",
            (username, salt, hashlib.sha256(auth).digest(), wrapped, int(time.time())))
        self.db.commit()
        return Session(self, cur.lastrowid, username, vault_key)

    @_locked
    def login(self, username: str, master: str) -> "Session":
        row = self.db.execute("SELECT id, username, salt, auth_hash, wrapped_key FROM users "
                              "WHERE username=?", (username.strip(),)).fetchone()
        # Same work whether or not the user exists, so timing doesn't reveal usernames.
        salt = row[2] if row else b"\0" * 16
        auth, wrap = _split(master or " ", salt)
        if not row or not hmac.compare_digest(hashlib.sha256(auth).digest(), row[3]):
            raise CryptoError("Wrong username or master password.")
        try:
            vault_key = _open(wrap, row[4], b"vault-key:" + row[1].lower().encode())
        except InvalidTag:
            raise CryptoError("The vault is damaged and cannot be unlocked.") from None
        return Session(self, row[0], row[1], vault_key)

    @_locked
    def change_master_password(self, session: "Session", old: str, new: str) -> None:
        self.login(session.username, old)  # verifies `old`
        check_master_password(new)
        salt = new_salt()
        auth, wrap = _split(new, salt)
        wrapped = _seal(wrap, session._key, b"vault-key:" + session.username.lower().encode())
        self.db.execute("UPDATE users SET salt=?, auth_hash=?, wrapped_key=? WHERE id=?",
                        (salt, hashlib.sha256(auth).digest(), wrapped, session.user_id))
        self.db.commit()

    @_locked
    def restore_backup(self, backup: "Backup", master: str) -> int:
        """Add the backup's account to this computer, keeping its master password.

        Returns the number of entries restored.
        """
        if self.user_exists(backup.username):
            raise CryptoError(f"A vault named “{backup.username}” already exists on this computer. "
                              "Unlock it and use More → Import entries from a backup instead.")
        key, items = backup.unlock(master)
        cur = self.db.execute(
            "INSERT INTO users (username, salt, auth_hash, wrapped_key, created) VALUES (?,?,?,?,?)",
            (backup.username, backup.salt, backup.auth_hash, backup.wrapped_key, int(time.time())))
        user_id = cur.lastrowid
        for data, updated in items:
            # Entry ids differ between devices and the ciphertext is bound to them: re-encrypt.
            eid = self.db.execute("INSERT INTO entries (user_id, blob, updated) VALUES (?, x'', ?)",
                                  (user_id, updated)).lastrowid
            self.db.execute("UPDATE entries SET blob=? WHERE id=?",
                            (_seal(key, _entry_json(data), f"entry:{user_id}:{eid}".encode()), eid))
        self.db.commit()
        return len(items)

    @_locked
    def delete_user(self, session: "Session", master: str) -> None:
        self.login(session.username, master)
        self.db.execute("DELETE FROM entries WHERE user_id=?", (session.user_id,))
        self.db.execute("DELETE FROM users WHERE id=?", (session.user_id,))
        self.db.commit()


class Session:
    """An unlocked vault. Call lock() to drop the key from memory as far as Python allows."""

    def __init__(self, store: VaultStore, user_id: int, username: str, key: bytes):
        self.store, self.user_id, self.username = store, user_id, username
        self._key = key

    def lock(self):
        self._key = None

    @property
    def locked(self) -> bool:
        return self._key is None

    def _aad(self, entry_id: int) -> bytes:
        return f"entry:{self.user_id}:{entry_id}".encode()

    def _need_key(self):
        if self._key is None:
            raise CryptoError("The vault is locked.")

    @_locked
    def entries(self):
        self._need_key()
        out = []
        for eid, blob, updated in self.store.db.execute(
                "SELECT id, blob, updated FROM entries WHERE user_id=?", (self.user_id,)):
            try:
                d = json.loads(_open(self._key, blob, self._aad(eid)))
            except (InvalidTag, ValueError):
                d = {"site": "(damaged entry)", "username": "", "password": "", "notes": ""}
            out.append(Entry(eid, d["site"], d["username"], d["password"], d.get("notes", ""), updated))
        out.sort(key=lambda e: (e.site.lower(), e.username.lower()))
        return out

    @_locked
    def save(self, entry: Entry) -> Entry:
        self._need_key()
        if not entry.site.strip():
            raise CryptoError("Enter a website or app name.")
        data = json.dumps({"site": entry.site.strip(), "username": entry.username,
                           "password": entry.password, "notes": entry.notes}).encode()
        now = int(time.time())
        db = self.store.db
        if entry.id is None:
            # Reserve the id first: the ciphertext is bound to it.
            cur = db.execute("INSERT INTO entries (user_id, blob, updated) VALUES (?, x'', ?)",
                             (self.user_id, now))
            entry.id = cur.lastrowid
        elif db.execute("SELECT 1 FROM entries WHERE id=? AND user_id=?",
                        (entry.id, self.user_id)).fetchone() is None:
            raise CryptoError("This entry no longer exists.")
        db.execute("UPDATE entries SET blob=?, updated=? WHERE id=? AND user_id=?",
                   (_seal(self._key, data, self._aad(entry.id)), now, entry.id, self.user_id))
        db.commit()
        entry.updated = now
        return entry

    @_locked
    def delete(self, entry_id: int) -> None:
        self._need_key()
        self.store.db.execute("DELETE FROM entries WHERE id=? AND user_id=?", (entry_id, self.user_id))
        self.store.db.commit()

    @_locked
    def export_backup(self) -> str:
        """The whole account as an encrypted backup (JSON), readable by the phone/web app.

        Everything stays encrypted exactly as in the database; opening the backup
        needs this account's master password.
        """
        self._need_key()
        from .. import __version__
        salt, auth_hash, wrapped = self.store.db.execute(
            "SELECT salt, auth_hash, wrapped_key FROM users WHERE id=?", (self.user_id,)).fetchone()
        b64 = lambda b: base64.b64encode(b).decode()
        entries = [{"id": str(eid), "blob": b64(blob), "updated": updated}
                   for eid, blob, updated in self.store.db.execute(
                       "SELECT id, blob, updated FROM entries WHERE user_id=? ORDER BY id", (self.user_id,))]
        return json.dumps({
            "format": BACKUP_FORMAT, "version": BACKUP_VERSION,
            "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "app": f"SecureCipher desktop {__version__}",
            "username": self.username, "user_id": str(self.user_id),
            "salt": b64(salt), "auth_hash": b64(auth_hash), "wrapped_key": b64(wrapped),
            "entries": entries,
        }, indent=1)

    def import_backup(self, backup: "Backup", master: str):
        """Merge a backup's entries into this vault.

        `master` is the master password of the backup's account. Entries that are
        already here (same site, username, password and notes) are skipped, so
        importing the same backup twice adds nothing. Returns (added, skipped).
        """
        _key, items = backup.unlock(master)
        return self.add_entries([data for data, _updated in items])

    def add_entries(self, items):
        """Add entries (dicts with site, username, password, notes), skipping any already here
        with the same site, username, password and notes. Returns (added, skipped)."""
        have = {_fingerprint(e.site, e.username, e.password, e.notes) for e in self.entries()}
        added = skipped = 0
        for data in items:
            fp = _fingerprint(data["site"], data["username"], data["password"], data["notes"])
            if fp in have:
                skipped += 1
                continue
            self.save(Entry(None, data["site"] or "(no name)", data["username"], data["password"], data["notes"]))
            have.add(fp)
            added += 1
        return added, skipped

def _entry_json(d: dict) -> bytes:
    return json.dumps({"site": d["site"], "username": d["username"],
                       "password": d["password"], "notes": d["notes"]}).encode()


def _fingerprint(site, username, password, notes):
    return (site.strip().lower(), username, password, notes or "")


class Backup:
    """A vault backup file made by the desktop or phone/web app (still encrypted)."""

    def __init__(self, username, user_id, salt, auth_hash, wrapped_key, entries):
        self.username, self.user_id = username, user_id
        self.salt, self.auth_hash, self.wrapped_key = salt, auth_hash, wrapped_key
        self.entries = entries  # [(entry id as text, blob, updated)]

    @classmethod
    def parse(cls, raw) -> "Backup":
        if isinstance(raw, str):
            raw = raw.encode()
        if len(raw) > MAX_BACKUP_BYTES:
            raise CryptoError("This file is too large to be a SecureCipher vault backup.")
        bad = CryptoError("This isn't a SecureCipher vault backup file.")
        try:
            j = json.loads(raw)
        except ValueError:
            raise bad from None
        if not isinstance(j, dict) or j.get("format") != BACKUP_FORMAT:
            raise bad
        if j.get("version") != BACKUP_VERSION:
            raise CryptoError("This backup was made by a newer version of SecureCipher. Update the app to open it.")
        try:
            d = lambda s: base64.b64decode(s, validate=True)
            username = str(j["username"]).strip()
            entries = [(str(e["id"]), d(e["blob"]), int(e.get("updated", 0))) for e in j["entries"]]
            b = cls(username, str(j["user_id"]), d(j["salt"]), d(j["auth_hash"]), d(j["wrapped_key"]), entries)
        except (KeyError, TypeError, ValueError):
            raise CryptoError("The backup file is damaged.") from None
        if not username or len(b.salt) != 16 or len(b.auth_hash) != 32 or any(len(e[1]) < 28 for e in entries):
            raise CryptoError("The backup file is damaged.")
        return b

    def unlock(self, master: str):
        """Check the master password and decrypt everything: (vault key, [(entry dict, updated)])."""
        auth, wrap = _split(master or " ", self.salt)
        if not hmac.compare_digest(hashlib.sha256(auth).digest(), self.auth_hash):
            raise CryptoError(f"Wrong master password for the backup of “{self.username}”.")
        try:
            key = _open(wrap, self.wrapped_key, b"vault-key:" + self.username.lower().encode())
        except InvalidTag:
            raise CryptoError("The backup file is damaged.") from None
        items = []
        for eid, blob, updated in self.entries:
            try:
                d = json.loads(_open(key, blob, f"entry:{self.user_id}:{eid}".encode()))
                items.append(({"site": str(d["site"]), "username": str(d.get("username", "")),
                               "password": str(d.get("password", "")), "notes": str(d.get("notes", ""))}, updated))
            except (InvalidTag, ValueError, KeyError, TypeError):
                raise CryptoError("The backup file is damaged or was modified.") from None
        return key, items


def import_v1(session: Session, db_path: str, key_path: str, username: str, password: str) -> int:
    """Copy entries from a SecureCipher 1.x vault (password_manager.db + secret.key).

    Returns the number of entries imported. The old files are only read.
    """
    try:
        with open(key_path, "rb") as f:
            fernet = Fernet(f.read().strip())
    except (OSError, ValueError) as e:
        raise CryptoError(f"Could not read the 1.x key file: {e}") from None
    try:
        old = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        row = old.execute("SELECT id, password FROM user_table WHERE username=?",
                          (username,)).fetchone()
    except sqlite3.Error as e:
        raise CryptoError(f"This is not a SecureCipher 1.x vault: {e}") from None
    legacy_hash = hashlib.sha256(password.encode()).hexdigest()
    if not row or not hmac.compare_digest(row[1], legacy_hash):
        old.close()
        raise CryptoError("Wrong 1.x username or password.")
    count = 0
    for site, user, enc in old.execute(
            "SELECT website, username, password FROM vault_table WHERE user_id=?", (row[0],)):
        try:
            pw = fernet.decrypt(enc if isinstance(enc, bytes) else enc.encode()).decode()
        except InvalidToken:
            raise CryptoError("The 1.x key file doesn't match this vault.") from None
        session.save(Entry(None, site or "(no name)", user or "", pw, "Imported from SecureCipher 1.x"))
        count += 1
    old.close()
    return count


def _restrict_permissions(path: str) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
