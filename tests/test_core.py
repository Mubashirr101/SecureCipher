import base64
import hashlib
import os
import sqlite3

import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import padding as sympad
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from PIL import Image

from securecipher.core import CryptoError, files, keys, rsa, stego, text, vault

PASS = "correct horse battery"


# ------------------------------------------------------------------ keys

def test_generated_key_roundtrip():
    k = keys.generate_key()
    assert len(keys.parse_raw_key(k)) == 32
    assert keys.parse_raw_key("not a key") is None
    assert keys.parse_raw_key(" " + k + "\n") is not None


def test_weak_passphrase_refused():
    with pytest.raises(CryptoError):
        text.encrypt_text("hi", "short")


def test_real_scrypt_cost_works(monkeypatch):
    monkeypatch.setattr(keys, "SCRYPT_N", 2 ** 17)
    assert len(keys.derive_key("password123", b"s" * 16)) == 32


# ------------------------------------------------------------------ text

@pytest.mark.parametrize("secret", [PASS, keys.generate_key()])
def test_text_roundtrip(secret):
    msg = "Héllo wörld 🔒\nline two"
    ct = text.encrypt_text(msg, secret)
    assert ct.startswith("SC2:")
    assert text.decrypt_text(ct, secret) == msg
    assert text.encrypt_text(msg, secret) != ct  # random nonce/salt


def test_text_wrong_key_and_tamper():
    ct = text.encrypt_text("secret", PASS)
    with pytest.raises(CryptoError):
        text.decrypt_text(ct, PASS + "x")
    raw = bytearray(base64.b64decode(ct[4:]))
    raw[-1] ^= 1
    with pytest.raises(CryptoError):
        text.decrypt_text("SC2:" + base64.b64encode(bytes(raw)).decode(), PASS)
    with pytest.raises(CryptoError):
        text.decrypt_text("SC2:!!!", PASS)
    with pytest.raises(CryptoError):
        text.decrypt_text("", PASS)


def test_text_key_vs_passphrase_mismatch():
    ct = text.encrypt_text("x", keys.generate_key())
    with pytest.raises(CryptoError, match="generated key"):
        text.decrypt_text(ct, PASS)


def test_text_tolerates_wrapped_lines():
    ct = text.encrypt_text("wrapped", PASS)
    assert text.decrypt_text(ct[:10] + "\n" + ct[10:] + "\n", PASS) == "wrapped"


def test_text_v1_legacy_cbc():
    key = os.urandom(32)
    iv = os.urandom(16)
    p = sympad.PKCS7(128).padder()
    data = p.update("legacy message".encode()) + p.finalize()
    enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    token = base64.b64encode(iv + enc.update(data) + enc.finalize()).decode()
    assert text.decrypt_text(token, base64.b64encode(key).decode()) == "legacy message"
    with pytest.raises(CryptoError):
        text.decrypt_text(token, base64.b64encode(os.urandom(32)).decode())


def test_vigenere_textbook():
    assert text.vigenere("ATTACKATDAWN", "LEMON") == "LXFOPVEFRNHR"
    assert text.vigenere("Attack at dawn!", "lemon") == "Lxfopv ef rnhr!"
    assert text.vigenere("Lxfopv ef rnhr!", "LEMON", decrypt=True) == "Attack at dawn!"
    with pytest.raises(CryptoError):
        text.vigenere("abc", "123")
    with pytest.raises(CryptoError):
        text.vigenere("abc", "")


# ------------------------------------------------------------------ rsa

@pytest.fixture(scope="module")
def alice_bob():
    a = rsa.generate_keypair(2048)
    b = rsa.generate_keypair(2048, passphrase="bob passphrase")
    return a, b


def test_rsa_hybrid_signed(alice_bob):
    (a_priv, a_pub), (b_priv, b_pub) = alice_bob
    a = rsa.load_private_key(a_priv)
    b = rsa.load_private_key(b_priv, "bob passphrase")
    long_msg = "x" * 10_000  # far beyond plain RSA-OAEP's limit
    armored = rsa.encrypt(long_msg, rsa.load_public_key(b_pub), signer_private=a)
    assert armored.startswith(rsa.BEGIN)
    res = rsa.decrypt(armored, b, rsa.load_public_key(a_pub))
    assert res.text == long_msg and res.signature == "verified"
    assert rsa.decrypt(armored, b).signature == "not-checked"
    # wrong sender key -> signature failure
    with pytest.raises(CryptoError, match="Signature"):
        rsa.decrypt(armored, b, rsa.load_public_key(b_pub))
    # wrong recipient
    with pytest.raises(CryptoError):
        rsa.decrypt(armored, a)


def test_rsa_unsigned_and_tamper(alice_bob):
    (_, _), (b_priv, b_pub) = alice_bob
    b = rsa.load_private_key(b_priv, "bob passphrase")
    armored = rsa.encrypt("hello", rsa.load_public_key(b_pub))
    assert rsa.decrypt(armored, b).signature == "unsigned"
    body = bytearray(base64.b64decode("".join(armored.splitlines()[1:-1])))
    body[-5] ^= 1
    with pytest.raises(CryptoError):
        rsa.decrypt(base64.b64encode(bytes(body)).decode(), b)
    with pytest.raises(CryptoError):
        rsa.decrypt("garbage", b)


def test_rsa_key_loading_errors(alice_bob):
    (a_priv, _), (b_priv, _) = alice_bob
    with pytest.raises(CryptoError, match="passphrase"):
        rsa.load_private_key(b_priv)
    with pytest.raises(CryptoError, match="Wrong passphrase"):
        rsa.load_private_key(b_priv, "nope")
    with pytest.raises(CryptoError, match="private key"):
        rsa.load_public_key(a_priv)
    with pytest.raises(CryptoError):
        rsa.load_private_key(b"junk")


def test_rsa_v1_legacy(alice_bob):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    (a_priv, a_pub), (b_priv, b_pub) = alice_bob
    a = rsa.load_private_key(a_priv)
    b = rsa.load_private_key(b_priv, "bob passphrase")
    ct = rsa.load_public_key(b_pub).encrypt(b"old", rsa._OAEP)
    sig = a.sign(ct, rsa._PSS, hashes.SHA256())
    msg = f"Ciphertext: {base64.b64encode(ct).decode()}\nSignature: {base64.b64encode(sig).decode()}"
    res = rsa.decrypt(msg, b, rsa.load_public_key(a_pub))
    assert res.text == "old" and res.signature == "verified"


# ------------------------------------------------------------------ files

@pytest.mark.parametrize("size", [0, 1, files.CHUNK - 1, files.CHUNK, files.CHUNK + 1, 3 * files.CHUNK + 7])
@pytest.mark.parametrize("secret", [PASS, keys.generate_key()])
def test_file_roundtrip(tmp_path, size, secret):
    src = tmp_path / "data.bin"
    data = os.urandom(size)
    src.write_bytes(data)
    enc = tmp_path / "data.bin.encrypted"
    dec = tmp_path / "out.bin"
    seen = []
    files.encrypt_file(str(src), str(enc), secret, progress=lambda d, t: seen.append((d, t)))
    assert seen[-1] == (size, size)
    files.decrypt_file(str(enc), str(dec), secret)
    assert dec.read_bytes() == data
    assert src.read_bytes() == data  # original untouched


def test_file_truncation_and_wrong_key(tmp_path):
    src = tmp_path / "a"
    src.write_bytes(os.urandom(2 * files.CHUNK + 10))
    enc = tmp_path / "a.encrypted"
    files.encrypt_file(str(src), str(enc), PASS)
    with pytest.raises(CryptoError, match="Wrong key"):
        files.decrypt_file(str(enc), str(tmp_path / "o1"), PASS + "!")
    # drop the last chunk: must be detected as truncation
    blob = enc.read_bytes()
    cut = tmp_path / "cut.encrypted"
    cut.write_bytes(blob[: files.HEADER_LEN + 2 * (files.CHUNK + files.TAG)])
    with pytest.raises(CryptoError, match="damaged|truncated"):
        files.decrypt_file(str(cut), str(tmp_path / "o2"), PASS)
    # failures leave no output and no temp files behind
    assert not (tmp_path / "o1").exists() and not (tmp_path / "o2").exists()
    assert not [p for p in os.listdir(tmp_path) if p.startswith(".sc-")]


def test_file_failure_keeps_existing_destination(tmp_path):
    src = tmp_path / "a"
    src.write_bytes(b"abc")
    enc = tmp_path / "a.encrypted"
    files.encrypt_file(str(src), str(enc), PASS)
    dest = tmp_path / "keep.txt"
    dest.write_bytes(b"precious")
    with pytest.raises(CryptoError):
        files.decrypt_file(str(enc), str(dest), "wrong passphrase")
    assert dest.read_bytes() == b"precious"


def test_file_same_path_refused(tmp_path):
    src = tmp_path / "a"
    src.write_bytes(b"abc")
    with pytest.raises(CryptoError):
        files.encrypt_file(str(src), str(src), PASS)


def test_file_v1_fernet(tmp_path):
    k = Fernet.generate_key()
    enc = tmp_path / "old.txt.encrypted"
    enc.write_bytes(Fernet(k).encrypt(b"v1 file"))
    out = tmp_path / files.default_decrypted_name("old.txt.encrypted")
    files.decrypt_file(str(enc), str(out), k.decode())
    assert out.read_bytes() == b"v1 file"
    assert out.name == "old.txt"


def test_default_names():
    assert files.default_decrypted_name("a.txt.ENCRYPTED") == "a.txt"
    assert files.default_decrypted_name("photo.jpg") == "photo.jpg.decrypted"


# ------------------------------------------------------------------ stego

@pytest.fixture
def image(tmp_path):
    p = tmp_path / "img.png"
    Image.new("RGB", (120, 80), (30, 60, 90)).save(p)
    return str(p)


def test_stego_plain_and_encrypted(tmp_path, image):
    out = stego.hide(image, "plain secret", str(tmp_path / "out.png"))
    assert stego.reveal(out) == "plain secret"
    out2 = stego.hide(image, "encrypted secret ✓", str(tmp_path / "out2.jpg"), password=PASS)
    assert out2.endswith(".png")
    with pytest.raises(stego.PasswordRequired):
        stego.reveal(out2)
    with pytest.raises(CryptoError):
        stego.reveal(out2, "wrong password!")
    assert stego.reveal(out2, PASS) == "encrypted secret ✓"


def test_stego_no_message_and_capacity(tmp_path, image):
    with pytest.raises(CryptoError, match="No hidden message"):
        stego.reveal(image)
    tiny = tmp_path / "tiny.png"
    Image.new("RGB", (8, 8)).save(tiny)
    with pytest.raises(CryptoError, match="too small"):
        stego.hide(str(tiny), "x" * 500, str(tmp_path / "t.png"))


@pytest.mark.parametrize("mode", ["L", "P", "RGBA", "LA"])
def test_stego_other_image_modes(tmp_path, mode):
    p = tmp_path / f"m.{mode}.png"
    Image.new(mode, (64, 64)).save(p)
    out = stego.hide(str(p), "mode test", str(tmp_path / "o.png"))
    assert stego.reveal(out) == "mode test"


# ------------------------------------------------------------------ vault

def test_vault_flow(tmp_path):
    path = str(tmp_path / "v" / "vault.db")
    store = vault.VaultStore(path)
    with pytest.raises(CryptoError):
        store.create_user("alice", "short")
    s = store.create_user("alice", "a long master pw")
    with pytest.raises(CryptoError, match="taken"):
        store.create_user("ALICE", "another long pw")
    e = s.save(vault.Entry(None, "github.com", "alice@x", "hunter2!", "2FA on"))
    s.save(vault.Entry(None, "Amazon", "al", "pw"))
    assert [x.site for x in s.entries()] == ["Amazon", "github.com"]
    e.password = "changed"
    s.save(e)
    assert {x.site: x.password for x in s.entries()}["github.com"] == "changed"

    # nothing readable on disk
    raw = open(path, "rb").read()
    assert b"github" not in raw and b"hunter2" not in raw and b"changed" not in raw

    with pytest.raises(CryptoError, match="Wrong"):
        store.login("alice", "a long master pX")
    with pytest.raises(CryptoError, match="Wrong"):
        store.login("nobody", "a long master pw")

    s2 = store.login("Alice", "a long master pw")
    assert len(s2.entries()) == 2
    s2.delete(e.id)
    assert len(s2.entries()) == 1
    s2.lock()
    with pytest.raises(CryptoError, match="locked"):
        s2.entries()

    # users are isolated
    bob = store.create_user("bob", "bob master pw!")
    assert bob.entries() == []
    remaining = store.login("alice", "a long master pw").entries()[0]
    bob.delete(remaining.id)  # another user's entry: must be ignored
    assert len(store.login("alice", "a long master pw").entries()) == 1
    store.close()


def test_vault_entry_swap_detected(tmp_path):
    store = vault.VaultStore(str(tmp_path / "vault.db"))
    s = store.create_user("a", "master password 1")
    e1 = s.save(vault.Entry(None, "one", "u", "p1"))
    e2 = s.save(vault.Entry(None, "two", "u", "p2"))
    b1 = store.db.execute("SELECT blob FROM entries WHERE id=?", (e1.id,)).fetchone()[0]
    store.db.execute("UPDATE entries SET blob=? WHERE id=?", (b1, e2.id))
    sites = [x.site for x in s.entries()]
    assert "(damaged entry)" in sites


def test_vault_change_master(tmp_path):
    store = vault.VaultStore(str(tmp_path / "vault.db"))
    s = store.create_user("a", "master password 1")
    s.save(vault.Entry(None, "site", "u", "p"))
    store.change_master_password(s, "master password 1", "master password 2")
    with pytest.raises(CryptoError):
        store.login("a", "master password 1")
    assert store.login("a", "master password 2").entries()[0].password == "p"


def test_vault_import_v1(tmp_path):
    key = Fernet.generate_key()
    (tmp_path / "secret.key").write_bytes(key)
    old = sqlite3.connect(tmp_path / "password_manager.db")
    old.execute("CREATE TABLE user_table (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, password TEXT)")
    old.execute("CREATE TABLE vault_table (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, "
                "website TEXT, username TEXT, password TEXT)")
    old.execute("INSERT INTO user_table (username, password) VALUES (?, ?)",
                ("me", hashlib.sha256(b"oldpw").hexdigest()))
    old.execute("INSERT INTO vault_table (user_id, website, username, password) VALUES (1, ?, ?, ?)",
                ("site.com", "me@x", Fernet(key).encrypt(b"old secret")))
    old.commit()
    old.close()
    store = vault.VaultStore(str(tmp_path / "new" / "vault.db"))
    s = store.create_user("me", "new master pw")
    with pytest.raises(CryptoError):
        vault.import_v1(s, str(tmp_path / "password_manager.db"), str(tmp_path / "secret.key"), "me", "bad")
    n = vault.import_v1(s, str(tmp_path / "password_manager.db"), str(tmp_path / "secret.key"), "me", "oldpw")
    assert n == 1 and s.entries()[0].password == "old secret"


def _tree(root):
    (root / "sub" / "empty").mkdir(parents=True)
    (root / "a.txt").write_text("alpha")
    (root / "sub" / "ünï ✓.bin").write_bytes(os.urandom(2 * 1024 * 1024 + 3))
    (root / "sub" / "zero").write_bytes(b"")


def test_encrypt_folder_roundtrip_and_delete(tmp_path):
    import zipfile
    from securecipher.core import files
    folder = tmp_path / "Holiday"
    _tree(folder)
    (tmp_path / "other").mkdir()
    extra = tmp_path / "other" / "Holiday"      # same name as the folder: must not collide
    extra.write_text("extra")
    big = (folder / "sub" / "ünï ✓.bin").read_bytes()
    enc, out = tmp_path / "x.zip.encrypted", tmp_path / "x.zip"
    seen = []
    packed = files.encrypt_many([str(folder), str(extra)], str(enc), "folder passphrase", lambda d, t: seen.append((d, t)))
    assert len(packed) == 4 and seen[-1][0] == seen[-1][1]
    assert b"a.txt" not in enc.read_bytes()      # names are hidden too
    files.decrypt_file(str(enc), str(out), "folder passphrase")
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        assert z.read("Holiday/a.txt") == b"alpha" and z.read("Holiday/sub/ünï ✓.bin") == big
        assert z.read("Holiday (2)") == b"extra" and "Holiday/sub/empty/" in z.namelist()
    # deleting the originals keeps anything that wasn't packed
    (folder / "sub" / "new.txt").write_text("arrived later")
    files.delete_sources(packed, [str(folder), str(extra)])
    assert [p.name for p in folder.rglob("*")] == ["sub", "new.txt"] and not extra.exists()


def test_encrypt_many_failure_leaves_nothing(tmp_path):
    from securecipher.core import files
    (tmp_path / "empty").mkdir()
    with pytest.raises(CryptoError, match="no files"):
        files.encrypt_many([str(tmp_path / "empty")], str(tmp_path / "o"), "long passphrase")
    (tmp_path / "a").write_text("a")
    with pytest.raises(CryptoError, match="different"):
        files.encrypt_many([str(tmp_path / "a")], str(tmp_path / "a"), "long passphrase")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a", "empty"]



def test_version_code_matches_version():
    import securecipher
    major, minor, patch = map(int, securecipher.__version__.split("."))
    assert securecipher.__version_code__ == major * 10000 + minor * 100 + patch
    root = os.path.join(os.path.dirname(__file__), "..")
    assert os.path.exists(os.path.join(root, "fastlane/metadata/android/en-US/changelogs",
                                       f"{securecipher.__version_code__}.txt"))
