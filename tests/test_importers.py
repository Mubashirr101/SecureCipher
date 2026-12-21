"""CSV exports of other password managers. The web app is tested against the same files."""

import json
from pathlib import Path

import pytest

from securecipher.core import CryptoError, vault
from securecipher.core.importers import parse_password_csv

FIX = Path(__file__).parent / "fixtures" / "csv"
EXPECTED = json.loads((FIX / "expected.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_csv_formats(name):
    text = (FIX / name).read_bytes().decode("utf-8")
    want = EXPECTED[name]
    if "error" in want:
        with pytest.raises(CryptoError, match=want["error"]):
            parse_password_csv(text)
        return
    entries, skipped = parse_password_csv(text)
    assert entries == want["entries"]
    assert skipped == want["skipped"]


def test_empty_and_huge_files_are_refused():
    with pytest.raises(CryptoError):
        parse_password_csv("\n \n")
    with pytest.raises(CryptoError, match="too large"):
        parse_password_csv("password\n" + "x" * (21 * 1024 * 1024))


def test_import_into_vault_skips_duplicates(tmp_path):
    store = vault.VaultStore(str(tmp_path / "v.db"))
    store.create_user("me", "a long master password")
    s = store.login("me", "a long master password")
    entries, _ = parse_password_csv((FIX / "duplicate.csv").read_text(encoding="utf-8"))
    assert s.add_entries(entries) == (1, 1)
    chrome, _ = parse_password_csv((FIX / "chrome.csv").read_text(encoding="utf-8"))
    assert s.add_entries(chrome) == (3, 0)
    assert s.add_entries(chrome) == (0, 3)
    assert {e.site for e in s.entries()} == {"Duplicate site", "github.com", "Bank", "android.example.org"}
