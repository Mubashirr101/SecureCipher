"""Streaming file encryption.

Format v2:
  header = "SCF2" | mode (1) | salt (16, zeros for generated keys) | nonce prefix (7) | chunk size u32
  then chunks of AES-256-GCM(chunk) with nonce = prefix | counter u32 | last-flag (1)
  and the header as associated data.

Files are processed in 1 MiB chunks, so size is not limited by memory. The
per-chunk counter and last-chunk flag stop chunks from being reordered,
dropped or the file from being truncated without detection.

Output is written to a temporary file next to the destination and only
renamed into place once everything succeeded, so a failure never leaves a
half-written file or touches an existing one.

Several files, or a whole folder, are packed into an ordinary .zip that is encrypted as it is
written (the unencrypted zip never touches the disk). The result is a normal encrypted file.

SecureCipher 1.x files (a single Fernet token, keyed with a Fernet key) can still be decrypted.
"""

import os
import struct
import tempfile
import zipfile

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import CryptoError
from .keys import SALT_BYTES, check_new_passphrase, derive_key, new_salt, parse_raw_key

MAGIC = b"SCF2"
MODE_KEY = 1
MODE_PASSPHRASE = 2
CHUNK = 1024 * 1024
TAG = 16
HEADER_LEN = 4 + 1 + SALT_BYTES + 7 + 4
ENCRYPTED_SUFFIX = ".encrypted"


def _nonce(prefix: bytes, counter: int, last: bool) -> bytes:
    if counter >= 2 ** 32:
        raise CryptoError("File too large.")
    return prefix + struct.pack(">I", counter) + (b"\x01" if last else b"\x00")


def _atomic_writer(dest: str):
    d = os.path.dirname(os.path.abspath(dest))
    fd, tmp = tempfile.mkstemp(prefix=".sc-", suffix=".tmp", dir=d)
    return os.fdopen(fd, "wb"), tmp


def _finish(out, tmp, dest, ok):
    out.close()
    if ok:
        os.replace(tmp, dest)
    else:
        try:
            os.remove(tmp)
        except OSError:
            pass


def default_encrypted_name(path: str) -> str:
    return path + ENCRYPTED_SUFFIX


def default_decrypted_name(path: str) -> str:
    if path.lower().endswith(ENCRYPTED_SUFFIX):
        return path[: -len(ENCRYPTED_SUFFIX)]
    return path + ".decrypted"


def _same_file(a: str, b: str) -> bool:
    return os.path.abspath(a) == os.path.abspath(b)


class _EncryptWriter:
    """A write-only file object that encrypts what is written to it into `out`."""

    def __init__(self, out, secret: str):
        raw = parse_raw_key(secret)
        if raw is not None:
            mode, salt, key = MODE_KEY, bytes(SALT_BYTES), raw
        else:
            salt = new_salt()
            mode, key = MODE_PASSPHRASE, derive_key(secret, salt)
        self._out = out
        self._prefix = os.urandom(7)
        self._header = MAGIC + bytes([mode]) + salt + self._prefix + struct.pack(">I", CHUNK)
        self._aes = AESGCM(key)
        self._buf = bytearray()
        self._counter = 0
        out.write(self._header)

    def _emit(self, data: bytes, last: bool):
        self._out.write(self._aes.encrypt(_nonce(self._prefix, self._counter, last), data, self._header))
        self._counter += 1

    def write(self, data) -> int:
        self._buf += data
        # a full chunk is held back until more data arrives: it might be the last one
        while len(self._buf) > CHUNK:
            self._emit(bytes(self._buf[:CHUNK]), False)
            del self._buf[:CHUNK]
        return len(data)

    def flush(self):
        pass

    def finish(self):
        self._emit(bytes(self._buf), True)
        self._buf.clear()


def _encrypt_to(dest: str, secret: str, produce) -> None:
    """Encrypt whatever `produce(writer)` writes into `dest`, atomically."""
    out, tmp = _atomic_writer(dest)
    ok = False
    try:
        w = _EncryptWriter(out, secret)
        produce(w)
        w.finish()
        out.flush()
        os.fsync(out.fileno())
        ok = True
    finally:
        _finish(out, tmp, dest, ok)


def encrypt_file(src: str, dest: str, secret: str, progress=None) -> None:
    """Encrypt `src` into `dest`. `progress(done_bytes, total_bytes)` is called per chunk."""
    check_new_passphrase(secret)
    if _same_file(src, dest):
        raise CryptoError("The output file must be different from the input file.")
    total = os.path.getsize(src)

    def produce(w):
        done = 0
        with open(src, "rb") as f:
            while chunk := f.read(CHUNK):
                w.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if progress and not done:
            progress(0, 0)

    _encrypt_to(dest, secret, produce)


def unique_name(name: str, taken) -> str:
    """`name`, or "name (2).ext" and so on if `taken(name)` says it is in use."""
    if not taken(name):
        return name
    head, base = os.path.split(name)
    suffix = ""
    if base.lower().endswith(ENCRYPTED_SUFFIX):
        base, suffix = base[: -len(ENCRYPTED_SUFFIX)], base[-len(ENCRYPTED_SUFFIX):]
    stem, ext = os.path.splitext(base)
    n = 2
    while taken(candidate := os.path.join(head, f"{stem} ({n}){ext}{suffix}")):
        n += 1
    return candidate


def _raise(e):
    raise e


def collect(paths):
    """List what is inside the chosen files and folders.

    Returns (files, dirs): files are (path, name in the zip), dirs are names of folders.
    Links to other folders are not followed. An unreadable folder is an error, never skipped.
    """
    found, dirs, used = [], [], set()
    for path in paths:
        path = os.path.abspath(path)
        top = unique_name(os.path.basename(path) or "folder", lambda n: n.lower() in used)
        used.add(top.lower())
        if not os.path.isdir(path):
            found.append((path, top))
            continue
        for folder, subdirs, names in os.walk(path, onerror=_raise):
            subdirs.sort()
            rel = os.path.relpath(folder, path)
            inside = top if rel == "." else top + "/" + rel.replace(os.sep, "/")
            dirs.append(inside)
            found += [(os.path.join(folder, n), f"{inside}/{n}") for n in sorted(names)]
    return found, dirs


def encrypt_many(paths, dest: str, secret: str, progress=None):
    """Encrypt files and folders into one encrypted .zip. Returns the list of files packed."""
    check_new_passphrase(secret)
    found, dirs = collect(paths)
    if not found:
        raise CryptoError("There are no files in there to encrypt.")
    if any(_same_file(p, dest) for p, _ in found):
        raise CryptoError("The output file must be different from the input files.")
    total = sum(os.path.getsize(p) for p, _ in found)

    def produce(w):
        done = 0
        with zipfile.ZipFile(w, "w", zipfile.ZIP_DEFLATED, compresslevel=1, strict_timestamps=False) as z:
            for name in dirs:
                z.writestr(zipfile.ZipInfo(name + "/"), b"")
            for path, name in found:
                info = zipfile.ZipInfo.from_file(path, name, strict_timestamps=False)
                info.compress_type = zipfile.ZIP_DEFLATED
                with open(path, "rb") as f, z.open(info, "w") as entry:
                    while chunk := f.read(CHUNK):
                        entry.write(chunk)
                        done += len(chunk)
                        if progress:
                            progress(done, total)

    _encrypt_to(dest, secret, produce)
    return [p for p, _ in found]


def delete_sources(packed, roots) -> None:
    """Remove files that were packed, then the chosen folders if nothing else is left in them."""
    for p in packed:
        os.remove(p)
    for root in roots:
        if os.path.isdir(root):
            for folder, _, _ in os.walk(root, topdown=False):
                try:
                    os.rmdir(folder)
                except OSError:
                    pass   # something new or a link is in there: leave it


def encrypted_files_in(paths):
    """The chosen files, with each folder replaced by the .encrypted files inside it."""
    out = []
    for path in paths:
        if os.path.isdir(path):
            out += [p for p, _ in collect([path])[0] if p.lower().endswith(ENCRYPTED_SUFFIX)]
        else:
            out.append(path)
    return out


def decrypt_file(src: str, dest: str, secret: str, progress=None) -> None:
    if not secret:
        raise CryptoError("Enter the key or passphrase used to encrypt this file.")
    if _same_file(src, dest):
        raise CryptoError("The output file must be different from the input file.")
    with open(src, "rb") as f:
        header = f.read(HEADER_LEN)
    if not header.startswith(MAGIC):
        return _decrypt_v1(src, dest, secret, progress)
    if len(header) < HEADER_LEN:
        raise CryptoError("The file is damaged (header too short).")

    mode = header[4]
    salt = header[5:5 + SALT_BYTES]
    prefix = header[5 + SALT_BYTES:12 + SALT_BYTES]
    (chunk_size,) = struct.unpack(">I", header[-4:])
    if mode == MODE_KEY:
        key = parse_raw_key(secret)
        if key is None:
            raise CryptoError("This file was encrypted with a generated key, not a passphrase.")
    elif mode == MODE_PASSPHRASE:
        key = derive_key(secret, salt)
    else:
        raise CryptoError("Unknown file format version.")
    if not 1 <= chunk_size <= 64 * 1024 * 1024:
        raise CryptoError("The file is damaged (bad chunk size).")

    aes = AESGCM(key)
    total = max(os.path.getsize(src) - HEADER_LEN, 0)
    done = 0
    out, tmp = _atomic_writer(dest)
    ok = False
    try:
        with open(src, "rb") as f:
            f.seek(HEADER_LEN)
            size = chunk_size + TAG
            counter = 0
            chunk = f.read(size)
            if len(chunk) < TAG:
                raise CryptoError("The file is damaged or truncated.")
            while True:
                nxt = f.read(size) if len(chunk) == size else b""
                last = not nxt
                try:
                    out.write(aes.decrypt(_nonce(prefix, counter, last), chunk, header))
                except InvalidTag:
                    if counter == 0:
                        raise CryptoError("Wrong key or passphrase.") from None
                    raise CryptoError("The file is damaged, truncated or was modified.") from None
                done += len(chunk)
                if progress:
                    progress(done, total)
                if last:
                    break
                if len(nxt) < TAG:
                    raise CryptoError("The file is damaged or truncated.")
                chunk, counter = nxt, counter + 1
        out.flush()
        os.fsync(out.fileno())
        ok = True
    finally:
        _finish(out, tmp, dest, ok)


def _decrypt_v1(src: str, dest: str, secret: str, progress) -> None:
    """SecureCipher 1.x: the whole file is one Fernet token."""
    try:
        fernet = Fernet(secret.strip().encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        raise CryptoError("This file isn't in SecureCipher 2 format. If it came from "
                          "SecureCipher 1.x, enter the Fernet key it was encrypted with.") from None
    with open(src, "rb") as f:
        token = f.read()
    try:
        data = fernet.decrypt(token)
    except InvalidToken:
        raise CryptoError("Wrong key, or this is not an encrypted SecureCipher file.") from None
    out, tmp = _atomic_writer(dest)
    ok = False
    try:
        out.write(data)
        ok = True
    finally:
        _finish(out, tmp, dest, ok)
    if progress:
        progress(len(token), len(token))
