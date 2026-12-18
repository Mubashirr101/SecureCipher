"""RSA public-key encryption with optional signatures.

Plain RSA-OAEP can only encrypt ~300 bytes, so messages use hybrid encryption:
a random AES-256-GCM key encrypts the message and RSA-OAEP(SHA-256) wraps
that key for the recipient. The sender can optionally sign with RSA-PSS.

Armored message:
  -----BEGIN SECURECIPHER MESSAGE-----
  base64( "SCR2" | flags | len(wrapped) u16 | wrapped | nonce | ciphertext [| len(sig) u16 | sig] )
  -----END SECURECIPHER MESSAGE-----
The signature covers everything before it.

SecureCipher 1.x output ("Ciphertext: ...\\nSignature: ...") can still be decrypted.
"""

import base64
import binascii
import os
import re
import struct

from cryptography.exceptions import InvalidSignature, InvalidTag, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import CryptoError

MAGIC = b"SCR2"
FLAG_SIGNED = 0x01
BEGIN = "-----BEGIN SECURECIPHER MESSAGE-----"
END = "-----END SECURECIPHER MESSAGE-----"
DEFAULT_BITS = 3072

_OAEP = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
_PSS = padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.MAX_LENGTH)


# ---------------------------------------------------------------- keys

def generate_keypair(bits: int = DEFAULT_BITS, passphrase: str = ""):
    """Return (private_pem, public_pem). The private key is encrypted if a passphrase is given."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    enc = (serialization.BestAvailableEncryption(passphrase.encode("utf-8"))
           if passphrase else serialization.NoEncryption())
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, enc)
    pub = key.public_key().public_bytes(serialization.Encoding.PEM,
                                        serialization.PublicFormat.SubjectPublicKeyInfo)
    return priv, pub


def private_key_is_encrypted(pem: bytes) -> bool:
    return b"ENCRYPTED" in pem


def load_private_key(pem: bytes, passphrase: str = ""):
    try:
        key = serialization.load_pem_private_key(
            pem, password=passphrase.encode("utf-8") if passphrase else None)
    except TypeError:
        raise CryptoError("This private key is protected: enter its passphrase.") from None
    except (ValueError, UnsupportedAlgorithm):
        if private_key_is_encrypted(pem):
            raise CryptoError("Wrong passphrase for this private key.") from None
        raise CryptoError("This file is not a valid private key (PEM).") from None
    if not isinstance(key, rsa.RSAPrivateKey):
        raise CryptoError("Only RSA private keys are supported.")
    return key


def load_public_key(pem: bytes):
    try:
        key = serialization.load_pem_public_key(pem)
    except (ValueError, UnsupportedAlgorithm):
        # Accept a private key file too, and use its public half.
        if b"PRIVATE KEY" in pem:
            raise CryptoError("This is a private key. Choose the public key file "
                              "(keep your private key to yourself).") from None
        raise CryptoError("This file is not a valid public key (PEM).") from None
    if not isinstance(key, rsa.RSAPublicKey):
        raise CryptoError("Only RSA public keys are supported.")
    return key


# ---------------------------------------------------------------- messages

def encrypt(plaintext: str, recipient_public, signer_private=None) -> str:
    if not plaintext:
        raise CryptoError("There is no text to encrypt.")
    if recipient_public is None:
        raise CryptoError("Load the recipient's public key first.")
    aes_key = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(12)
    wrapped = recipient_public.encrypt(aes_key, _OAEP)
    flags = FLAG_SIGNED if signer_private is not None else 0
    head = MAGIC + bytes([flags]) + struct.pack(">H", len(wrapped)) + wrapped + nonce
    body = head + AESGCM(aes_key).encrypt(nonce, plaintext.encode("utf-8"), head)
    if signer_private is not None:
        sig = signer_private.sign(body, _PSS, hashes.SHA256())
        body += sig + struct.pack(">H", len(sig))
    b64 = base64.b64encode(body).decode("ascii")
    lines = [b64[i:i + 64] for i in range(0, len(b64), 64)]
    return "\n".join([BEGIN, *lines, END])


class Decrypted:
    """Result of decryption. `signature` is one of: 'verified', 'unsigned', 'not-checked'."""

    def __init__(self, text: str, signature: str):
        self.text = text
        self.signature = signature


def decrypt(message: str, recipient_private, sender_public=None) -> Decrypted:
    if recipient_private is None:
        raise CryptoError("Load your private key first.")
    msg = message.strip()
    if not msg:
        raise CryptoError("There is no text to decrypt.")
    if msg.startswith("Ciphertext:"):
        return _decrypt_v1(msg, recipient_private, sender_public)
    m = re.search(re.escape(BEGIN) + r"(.*?)" + re.escape(END), msg, re.S)
    payload = "".join((m.group(1) if m else msg).split())
    try:
        blob = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        raise CryptoError("This is not a SecureCipher RSA message.") from None
    if not blob.startswith(MAGIC) or len(blob) < 7:
        raise CryptoError("This is not a SecureCipher RSA message.")
    flags = blob[4]
    (wlen,) = struct.unpack(">H", blob[5:7])
    head_end = 7 + wlen + 12
    if len(blob) < head_end + 16:
        raise CryptoError("The message is damaged or incomplete.")

    signed = bool(flags & FLAG_SIGNED)
    status = "unsigned"
    if signed:
        if len(blob) < head_end + 18:
            raise CryptoError("The message is damaged or incomplete.")
        (slen,) = struct.unpack(">H", blob[-2:])
        sig, body = blob[-2 - slen:-2], blob[:-2 - slen]
        if len(body) < head_end + 16:
            raise CryptoError("The message is damaged or incomplete.")
        if sender_public is not None:
            try:
                sender_public.verify(sig, body, _PSS, hashes.SHA256())
            except InvalidSignature:
                raise CryptoError("Signature check FAILED: the message was not signed by this "
                                  "sender's key, or it was modified.") from None
            status = "verified"
        else:
            status = "not-checked"
    else:
        body = blob

    head = body[:head_end]
    wrapped, nonce = head[7:7 + wlen], head[7 + wlen:]
    try:
        aes_key = recipient_private.decrypt(wrapped, _OAEP)
        data = AESGCM(aes_key).decrypt(nonce, body[head_end:], head)
    except (ValueError, InvalidTag):
        raise CryptoError("This message was not encrypted for your private key, "
                          "or it was modified.") from None
    return Decrypted(data.decode("utf-8", errors="replace"), status)


def _decrypt_v1(msg: str, recipient_private, sender_public) -> Decrypted:
    fields = dict(re.findall(r"^(Ciphertext|Signature):\s*(\S+)\s*$", msg, re.M))
    try:
        ct = base64.b64decode(fields["Ciphertext"], validate=True)
        sig = base64.b64decode(fields["Signature"], validate=True) if "Signature" in fields else None
    except (KeyError, binascii.Error, ValueError):
        raise CryptoError("This SecureCipher 1.x message is damaged.") from None
    status = "unsigned"
    if sig is not None:
        if sender_public is not None:
            try:
                sender_public.verify(sig, ct, _PSS, hashes.SHA256())
            except InvalidSignature:
                raise CryptoError("Signature check FAILED for this message.") from None
            status = "verified"
        else:
            status = "not-checked"
    try:
        data = recipient_private.decrypt(ct, _OAEP)
    except ValueError:
        raise CryptoError("This message was not encrypted for your private key.") from None
    return Decrypted(data.decode("utf-8", errors="replace"), status)
