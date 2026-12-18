"""Text encryption.

Format v2 (current):  "SC2:" + base64( mode | [salt] | nonce | AES-256-GCM ciphertext+tag )
  mode 0x01 = generated key, 0x02 = passphrase (16-byte salt follows).
AES-GCM is authenticated: tampering or a wrong key is detected, never silently
producing garbage.

Format v1 (SecureCipher 1.x, decrypt only): base64( iv | AES-CBC ciphertext ),
PKCS7 padded, keyed with a raw 32-byte key.
"""

import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import CryptoError
from .keys import check_new_passphrase, derive_key, new_salt, parse_raw_key

PREFIX = "SC2:"
MODE_KEY = 1
MODE_PASSPHRASE = 2
NONCE_BYTES = 12
_AAD = b"SecureCipher text v2"


def encrypt_bytes(data: bytes, secret: str) -> bytes:
    check_new_passphrase(secret)
    raw = parse_raw_key(secret)
    if raw is not None:
        head, key = bytes([MODE_KEY]), raw
    else:
        salt = new_salt()
        head, key = bytes([MODE_PASSPHRASE]) + salt, derive_key(secret, salt)
    nonce = os.urandom(NONCE_BYTES)
    return head + nonce + AESGCM(key).encrypt(nonce, data, _AAD + head)


def decrypt_bytes(blob: bytes, secret: str) -> bytes:
    if not secret:
        raise CryptoError("Enter the key or passphrase used to encrypt.")
    if not blob:
        raise CryptoError("The encrypted data is empty.")
    mode = blob[0]
    if mode == MODE_KEY:
        key = parse_raw_key(secret)
        if key is None:
            raise CryptoError("This text was encrypted with a generated key, not a passphrase.")
        head = blob[:1]
    elif mode == MODE_PASSPHRASE:
        head = blob[:17]
        if len(head) < 17:
            raise CryptoError("The encrypted data is damaged or incomplete.")
        key = derive_key(secret, head[1:])
    else:
        raise CryptoError("Unknown encryption format.")
    rest = blob[len(head):]
    if len(rest) < NONCE_BYTES + 16:
        raise CryptoError("The encrypted data is damaged or incomplete.")
    try:
        return AESGCM(key).decrypt(rest[:NONCE_BYTES], rest[NONCE_BYTES:], _AAD + head)
    except InvalidTag:
        raise CryptoError("Wrong key or passphrase, or the text was modified.") from None


def encrypt_text(plaintext: str, secret: str) -> str:
    if not plaintext:
        raise CryptoError("There is no text to encrypt.")
    blob = encrypt_bytes(plaintext.encode("utf-8"), secret)
    return PREFIX + base64.b64encode(blob).decode("ascii")


def decrypt_text(ciphertext: str, secret: str) -> str:
    token = "".join(ciphertext.split())  # tolerate line breaks from copy/paste
    if not token:
        raise CryptoError("There is no text to decrypt.")
    if token.startswith(PREFIX):
        try:
            blob = base64.b64decode(token[len(PREFIX):], validate=True)
        except (binascii.Error, ValueError):
            raise CryptoError("The encrypted text is not valid (bad base64).") from None
        data = decrypt_bytes(blob, secret)
    else:
        data = _decrypt_v1(token, secret)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise CryptoError("Decrypted data is not text.") from None


def _decrypt_v1(token: str, secret: str) -> bytes:
    """Decrypt text produced by SecureCipher 1.x (AES-256-CBC, no authentication)."""
    key = parse_raw_key(secret)
    if key is None:
        raise CryptoError("Wrong key: SecureCipher 1.x text needs the generated AES key.")
    try:
        blob = base64.b64decode(token, validate=True)
    except (binascii.Error, ValueError):
        raise CryptoError("The encrypted text is not valid.") from None
    if len(blob) < 32 or len(blob) % 16:
        raise CryptoError("The encrypted text is not valid.")
    dec = Cipher(algorithms.AES(key), modes.CBC(blob[:16])).decryptor()
    padded = dec.update(blob[16:]) + dec.finalize()
    try:
        unpadder = padding.PKCS7(128).unpadder()
        return unpadder.update(padded) + unpadder.finalize()
    except ValueError:
        raise CryptoError("Wrong key, or the text is damaged.") from None


def vigenere(text: str, key: str, decrypt: bool = False) -> str:
    """Classical Vigenère cipher (A-Z only). For learning only: it is NOT secure.

    Only letters of the key are used, and the key advances only on letters of
    the text, as in the textbook cipher. Case is preserved, other characters
    pass through unchanged.
    """
    shifts = [ord(c) - ord("a") for c in key.lower() if "a" <= c <= "z"]
    if not shifts:
        raise CryptoError("The Vigenère key must contain at least one letter (A-Z).")
    out, i = [], 0
    for ch in text:
        if "a" <= ch <= "z" or "A" <= ch <= "Z":
            base = ord("A") if ch.isupper() else ord("a")
            s = shifts[i % len(shifts)]
            if decrypt:
                s = -s
            out.append(chr((ord(ch) - base + s) % 26 + base))
            i += 1
        else:
            out.append(ch)
    return "".join(out)
