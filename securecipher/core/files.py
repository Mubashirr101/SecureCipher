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

SecureCipher 1.x files (a single Fernet token, keyed with a Fernet key) can still be decrypted.
"""

import os
import struct
import tempfile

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


def encrypt_file(src: str, dest: str, secret: str, progress=None) -> None:
    """Encrypt `src` into `dest`. `progress(done_bytes, total_bytes)` is called per chunk."""
    check_new_passphrase(secret)
    if _same_file(src, dest):
        raise CryptoError("The output file must be different from the input file.")
    raw = parse_raw_key(secret)
    if raw is not None:
        mode, salt, key = MODE_KEY, bytes(SALT_BYTES), raw
    else:
        salt = new_salt()
        mode, key = MODE_PASSPHRASE, derive_key(secret, salt)
    prefix = os.urandom(7)
    header = MAGIC + bytes([mode]) + salt + prefix + struct.pack(">I", CHUNK)
    aes = AESGCM(key)
    total = os.path.getsize(src)
    done = 0

    out, tmp = _atomic_writer(dest)
    ok = False
    try:
        out.write(header)
        with open(src, "rb") as f:
            counter = 0
            chunk = f.read(CHUNK)
            while True:
                nxt = f.read(CHUNK) if len(chunk) == CHUNK else b""
                last = not nxt
                out.write(aes.encrypt(_nonce(prefix, counter, last), chunk, header))
                done += len(chunk)
                if progress:
                    progress(done, total)
                if last:
                    break
                chunk, counter = nxt, counter + 1
        out.flush()
        os.fsync(out.fileno())
        ok = True
    finally:
        _finish(out, tmp, dest, ok)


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
