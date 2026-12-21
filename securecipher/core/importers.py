"""Read the CSV exports of other password managers into vault entries.

Works with the exports of Chrome/Edge/Brave, Firefox, Safari/Apple Passwords, Bitwarden,
1Password, LastPass, KeePass/KeePassXC, Dashlane, Proton Pass and anything with similar
columns. The phone/web app (web/src/core.js, parsePasswordCsv) follows exactly the same
rules; tests/fixtures/csv holds the shared test files.

Rules: the site is the entry's name, else the web address's host; the web address and any
TOTP secret are kept in the notes; rows with neither a username nor a password (secure
notes, cards) are skipped.
"""

import csv
import io
from urllib.parse import urlsplit

from . import CryptoError

MAX_CSV_BYTES = 20 * 1024 * 1024

SITE = ("name", "title", "account")
URL = ("url", "login_uri", "web site", "website", "uri", "login_url", "hostname")
USER = ("username", "login_username", "login name", "user name", "user", "login", "username1")
EMAIL = ("email", "e-mail", "username2")
PASSWORD = ("password", "login_password", "pass")
NOTES = ("notes", "note", "extra", "comments", "comment")
TOTP = ("totp", "login_totp", "otpauth", "otp", "otpsecret")
NOT_A_URL = {"http://sn", "http://", "https://"}   # LastPass marks secure notes with http://sn


def _host(url: str) -> str:
    try:
        host = urlsplit(url if "://" in url else "https://" + url).hostname or ""
    except ValueError:
        host = ""
    return host[4:] if host.startswith("www.") else host


def parse_password_csv(text: str):
    """Returns (entries, skipped): entries are dicts with site, username, password and notes."""
    if len(text.encode("utf-8", "surrogatepass")) > MAX_CSV_BYTES:
        raise CryptoError("That file is too large to be a password export.")
    text = text.lstrip("\ufeff")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        raise CryptoError("That file is empty.")
    header = [h.strip().lower() for h in rows[0]]

    def col(names):
        for n in names:
            if n in header:
                return header.index(n)
        return None

    idx = {k: col(v) for k, v in (("site", SITE), ("url", URL), ("user", USER), ("email", EMAIL),
                                  ("password", PASSWORD), ("notes", NOTES), ("totp", TOTP))}
    if idx["password"] is None:
        raise CryptoError("This doesn't look like a password export: it has no password column. "
                          "Export your passwords as CSV from the other app, and choose that file.")

    def get(row, key):
        i = idx[key]
        if i is None or i >= len(row):
            return ""
        return row[i].replace("\r\n", "\n").replace("\r", "\n")

    entries, skipped = [], 0
    for row in rows[1:]:
        username = get(row, "user").strip() or get(row, "email").strip()
        password = get(row, "password")
        if not username and not password:
            skipped += 1
            continue
        url = get(row, "url").strip()
        if url.lower() in NOT_A_URL:
            url = ""
        site = get(row, "site").strip() or _host(url) or url or "(no name)"
        notes = [get(row, "notes").strip()]
        if url:
            notes.append("URL: " + url)
        totp = get(row, "totp").strip()
        if totp:
            notes.append("TOTP secret: " + totp)
        entries.append({"site": site, "username": username, "password": password,
                        "notes": "\n".join(n for n in notes if n)})
    return entries, skipped
