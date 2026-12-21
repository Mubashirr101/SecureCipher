"""Password strength and the vault's password health check (weak, reused, old passwords).

The phone/web app (web/src/app.js, healthReport) follows the same rules.
"""

import math
import time

OLD_AFTER_DAYS = 365


def password_strength(pw: str):
    """Return (score 0-4, label). A rough estimate from length and character variety."""
    if not pw:
        return 0, ""
    pool = 0
    pool += 26 if any(c.islower() for c in pw) else 0
    pool += 26 if any(c.isupper() for c in pw) else 0
    pool += 10 if any(c.isdigit() for c in pw) else 0
    pool += 33 if any(not c.isalnum() for c in pw) else 0
    unique = len(set(pw))
    bits = min(len(pw), unique * 2) * math.log2(max(pool, 2))
    if pw.lower() in _COMMON:
        bits = 0
    for limit, score, text in ((28, 0, "Very weak"), (40, 1, "Weak"), (60, 2, "Fair"), (80, 3, "Strong")):
        if bits < limit:
            return score, text
    return 4, "Very strong"


_COMMON = {"password", "password1", "password123", "123456", "12345678", "123456789", "qwerty",
           "111111", "abc123", "letmein", "iloveyou", "admin", "welcome", "monkey", "dragon",
           "qwertyuiop", "1234567890", "passw0rd"}


def health_report(entries, now=None):
    """Find weak, reused, old and empty passwords.

    `entries` are vault entries (with id, site, username, password, updated). Returns a dict:
    {"weak": [ids], "reused": [[ids sharing one password], ...], "old": [ids], "empty": [ids],
     "issues": {id: ["weak", "reused", ...]}, "checked": n}
    """
    now = time.time() if now is None else now
    weak, old, empty, by_pw = [], [], [], {}
    for e in entries:
        if not e.password:
            empty.append(e.id)
            continue
        if password_strength(e.password)[0] <= 1:
            weak.append(e.id)
        if e.updated and now - e.updated > OLD_AFTER_DAYS * 86400:
            old.append(e.id)
        by_pw.setdefault(e.password, []).append(e.id)
    reused = [ids for ids in by_pw.values() if len(ids) > 1]
    issues = {}
    for kind, ids in (("weak", weak), ("reused", [i for g in reused for i in g]), ("old", old), ("empty", empty)):
        for i in ids:
            issues.setdefault(i, []).append(kind)
    return {"weak": weak, "reused": reused, "old": old, "empty": empty, "issues": issues,
            "checked": len(entries)}
