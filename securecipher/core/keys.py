"""Key handling shared by text, file and steganography encryption.

A "secret" typed by the user is either:
  * a generated key: URL-safe base64 of exactly 32 random bytes (AES-256), or
  * a passphrase: anything else, stretched with scrypt and a random salt.
"""

import base64
import binascii
import os
import secrets

from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from . import CryptoError

KEY_BYTES = 32
SALT_BYTES = 16

# scrypt cost: 2**17 * 128 * 8 bytes = 128 MiB of memory, roughly 0.3-0.5 s.
# Deliberately slow to make guessing passphrases expensive.
SCRYPT_N = 2 ** 17
SCRYPT_R = 8
SCRYPT_P = 1

MIN_PASSPHRASE_LEN = 8


def generate_key() -> str:
    """A fresh random AES-256 key, as text the user can copy and store."""
    return base64.urlsafe_b64encode(secrets.token_bytes(KEY_BYTES)).decode("ascii")


def parse_raw_key(secret: str):
    """Return 32 key bytes if `secret` is a generated key, else None."""
    s = secret.strip()
    if len(s) != 44:
        return None
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            raw = decoder(s.encode("ascii"))
        except (binascii.Error, ValueError, UnicodeEncodeError):
            continue
        if len(raw) == KEY_BYTES:
            return raw
    return None


def derive_key(passphrase: str, salt: bytes, length: int = KEY_BYTES) -> bytes:
    if not passphrase:
        raise CryptoError("The key or passphrase is empty.")
    kdf = Scrypt(salt=salt, length=length, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P)
    return kdf.derive(passphrase.encode("utf-8"))


def new_salt() -> bytes:
    return os.urandom(SALT_BYTES)


def check_new_passphrase(secret: str) -> None:
    """Refuse obviously weak passphrases when *encrypting* (decrypting accepts anything)."""
    if parse_raw_key(secret) is not None:
        return
    if len(secret) < MIN_PASSPHRASE_LEN:
        raise CryptoError(
            f"Use a passphrase of at least {MIN_PASSPHRASE_LEN} characters, "
            "or click Generate Key."
        )
