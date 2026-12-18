"""The web/phone app and the desktop app must read each other's output.

Runs web/tests/compat.cjs under Node (skipped if Node isn't installed).
Uses the real scrypt cost, because it's part of the format.
"""

import base64
import hashlib
import json
import os
import shutil
import subprocess

import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, padding as sympad, serialization
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from PIL import Image

from securecipher.core import files, keys, rsa, stego, text

NODE = shutil.which("node")
SCRIPT = os.path.join(os.path.dirname(__file__), "..", "web", "tests", "compat.cjs")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js not installed")


@pytest.fixture
def real_scrypt(monkeypatch):
    monkeypatch.setattr(keys, "SCRYPT_N", 2 ** 17)


def _node(mode, d):
    r = subprocess.run([NODE, SCRIPT, mode, str(d)], capture_output=True, text=True, encoding="utf-8", timeout=600)
    print(r.stdout)
    assert r.returncode == 0, r.stdout + r.stderr


def _rgba(path):
    im = Image.open(path).convert("RGBA")
    return {"w": im.width, "h": im.height, "rgba": base64.b64encode(im.tobytes()).decode()}


def test_web_and_desktop_formats(tmp_path, real_scrypt):
    plain = "Compatibility check: ünïcödé ✓ " + "x" * 2000
    key = keys.generate_key()
    v = {"plain": plain}
    v["text_key"] = {"secret": key, "ct": text.encrypt_text(plain, key)}
    v["text_pass"] = {"secret": "desktop passphrase", "ct": text.encrypt_text(plain, "desktop passphrase")}
    raw = os.urandom(32)
    iv = os.urandom(16)
    p = sympad.PKCS7(128).padder()
    enc = Cipher(algorithms.AES(raw), modes.CBC(iv)).encryptor()
    v["text_v1"] = {"secret": base64.b64encode(raw).decode(),
                    "ct": base64.b64encode(iv + enc.update(p.update(b"legacy message") + p.finalize()) + enc.finalize()).decode()}

    a_priv, a_pub = rsa.generate_keypair(2048)
    b_priv, b_pub = rsa.generate_keypair(3072, passphrase="bob key pass")
    bob = rsa.load_private_key(b_priv, "bob key pass")
    msg = rsa.encrypt(plain, rsa.load_public_key(b_pub), rsa.load_private_key(a_priv))
    # SecureCipher 1.x keys were PKCS#1 ("RSA PRIVATE KEY")
    k1 = rsa.load_private_key(rsa.generate_keypair(2048)[0])
    pkcs1 = k1.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                             serialization.NoEncryption())
    k1_pub = k1.public_key()
    ct1 = k1_pub.encrypt(b"old rsa", rsa._OAEP)
    sig1 = k1.sign(ct1, rsa._PSS, hashes.SHA256())
    v["rsa"] = {"bob_priv_enc": b_priv.decode(), "bob_pass": "bob key pass", "bob_pub": b_pub.decode(),
                "alice_pub": a_pub.decode(), "msg_signed": msg, "pkcs1_priv": pkcs1.decode(),
                "pkcs1_pub": k1_pub.public_bytes(serialization.Encoding.PEM,
                                                 serialization.PublicFormat.SubjectPublicKeyInfo).decode(),
                "v1_msg": f"Ciphertext: {base64.b64encode(ct1).decode()}\nSignature: {base64.b64encode(sig1).decode()}"}

    v["files"] = []
    for name, size, secret in (("empty, key", 0, key), ("exact chunk, passphrase", files.CHUNK, "file passphrase"),
                               ("3 chunks, key", 2 * files.CHUNK + 1, key)):
        src, dst = tmp_path / "src", tmp_path / "dst"
        data = os.urandom(size)
        src.write_bytes(data)
        files.encrypt_file(str(src), str(dst), secret)
        v["files"].append({"name": name, "secret": secret, "plain": base64.b64encode(data).decode(),
                           "enc": base64.b64encode(dst.read_bytes()).decode()})
    fk = Fernet.generate_key()
    v["files"].append({"name": "1.x Fernet", "secret": fk.decode(), "plain": base64.b64encode(b"v1 file data").decode(),
                       "enc": base64.b64encode(Fernet(fk).encrypt(b"v1 file data")).decode()})

    cover = tmp_path / "cover.png"
    Image.new("RGB", (100, 80), (40, 90, 140)).save(cover)
    v["stego"] = []
    for name, pw in (("plain", ""), ("encrypted", "stego password")):
        out = stego.hide(str(cover), "desktop secret ✓", str(tmp_path / f"s_{name}.png"), pw)
        v["stego"].append({"name": name, "password": pw, "message": "desktop secret ✓", **_rgba(out)})

    (tmp_path / "py.json").write_text(json.dumps(v), encoding="utf-8")
    _node("check", tmp_path)
    _node("make", tmp_path)

    js = json.loads((tmp_path / "js.json").read_text(encoding="utf-8"))
    assert text.decrypt_text(js["text_key"], js["key"]) == js["plain"]
    assert text.decrypt_text(js["text_pass"], "browser passphrase") == js["plain"]
    signer_pub = rsa.load_public_key(js["js_pub"].encode())
    rsa.load_private_key(js["js_priv_enc"].encode(), "js key pass")  # browser-encrypted PKCS#8 loads
    res = rsa.decrypt(js["rsa_to_bob"], bob, signer_pub)
    assert res.text == js["plain"] and res.signature == "verified"
    data = base64.b64decode(js["file_plain"])
    for name, secret in (("file_pass", "browser passphrase"), ("file_key", js["key"])):
        enc, out = tmp_path / name, tmp_path / (name + ".out")
        enc.write_bytes(base64.b64decode(js[name]))
        files.decrypt_file(str(enc), str(out), secret)
        assert hashlib.sha256(out.read_bytes()).digest() == hashlib.sha256(data).digest()
    s = js["stego"]
    img = tmp_path / "js_stego.png"
    Image.frombytes("RGBA", (s["w"], s["h"]), base64.b64decode(s["rgba"])).save(img)
    assert stego.reveal(str(img), s["password"]) == s["message"]
