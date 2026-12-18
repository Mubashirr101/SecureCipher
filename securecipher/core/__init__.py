"""Cryptographic core of SecureCipher.

Nothing in this package imports Qt, so it can be unit-tested and reused
without a display.
"""


class CryptoError(Exception):
    """A user-facing error: wrong key, damaged data, unsupported input."""
