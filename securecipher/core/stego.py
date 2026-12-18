"""LSB image steganography, optionally encrypted.

The message is hidden in the least significant bit of each colour channel
(via the `stegano` library, compatible with SecureCipher 1.x images).
With a password, the message is first encrypted with AES-256-GCM (see text.py),
so someone who finds the hidden data still cannot read it.

The output is always PNG: lossy formats such as JPEG destroy the hidden bits.
"""

from PIL import Image, UnidentifiedImageError
from stegano import lsb

from . import CryptoError
from .text import PREFIX as ENCRYPTED_PREFIX
from .text import decrypt_text, encrypt_text


class PasswordRequired(CryptoError):
    pass


def _open(path: str) -> Image.Image:
    try:
        img = Image.open(path)
        img.load()
    except (FileNotFoundError, UnidentifiedImageError, OSError) as e:
        raise CryptoError(f"Could not open the image: {e}") from None
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if "A" in img.getbands() or img.mode == "P" else "RGB")
    return img


def capacity_chars(path: str) -> int:
    """Approximate number of ASCII characters the image can hold."""
    img = _open(path)
    return max((img.width * img.height * 3) // 8 - 16, 0)


def hide(src: str, message: str, dest: str, password: str = "") -> None:
    if not message:
        raise CryptoError("Enter the message to hide.")
    payload = encrypt_text(message, password) if password else message
    img = _open(src)
    needed = len(payload.encode("utf-8")) + 16
    if needed > capacity_chars(src):
        raise CryptoError(f"The image is too small for this message: it holds about "
                          f"{capacity_chars(src):,} characters, the message needs {needed:,}. "
                          "Use a larger image or a shorter message.")
    try:
        out = lsb.hide(img, payload)
    except Exception as e:  # stegano raises plain Exception for capacity errors
        raise CryptoError(f"Could not hide the message: {e}") from None
    if not dest.lower().endswith(".png"):
        dest += ".png"
    out.save(dest, format="PNG")
    return dest


def reveal(src: str, password: str = "") -> str:
    img = _open(src)
    try:
        payload = lsb.reveal(img)
    except Exception:
        payload = None
    if not payload:
        raise CryptoError("No hidden message was found in this image.")
    if payload.startswith(ENCRYPTED_PREFIX):
        if not password:
            raise PasswordRequired("This hidden message is encrypted. Enter its password.")
        return decrypt_text(payload, password)
    return payload
