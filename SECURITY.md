# Security policy

SecureCipher protects files, messages and passwords, so security reports are very welcome.

## Supported versions

Only the latest release gets security fixes. Please update before reporting.

| Version | Supported |
| ------- | --------- |
| 2.x (latest release) | ✅ |
| 1.x (the original app) | ❌ (its files and vaults can still be opened and upgraded by 2.x) |

## Reporting a vulnerability

**Please don't open a public issue for a security problem.**

Report it privately on GitHub instead: open the repository's **Security** tab and choose
**Report a vulnerability**. Only the maintainer can see the report.

Please include:

- which app and version (Windows/desktop, phone app, or the web/single-file version),
- what an attacker can do, and what they need first (the encrypted file? the phone, unlocked?),
- steps or a small proof of concept to reproduce it.

This is a one-person project, so replies are best effort: I aim to answer within a week and to
release a fix as soon as I can. I'll credit you in the release notes unless you'd rather not be
named.

## What counts

In scope, for example:

- reading or changing encrypted text, files, hidden messages or vault entries without the key,
  passphrase or master password,
- weaknesses in how keys are derived, stored or wiped (scrypt, AES-256-GCM, RSA-OAEP/PSS),
- the phone or web app sending data anywhere (they are designed to make no network connections
  at all), or a way around their Content-Security-Policy,
- the Android app leaking vault data to other apps, screenshots or backups, or a way around
  fingerprint unlock,
- a malicious file, image, QR code, backup or CSV that makes the apps run code or corrupt a vault.

Out of scope:

- attacks that need the device already compromised (malware, a keylogger, root access) or the
  vault unlocked and left unattended,
- the Vigenère cipher being weak: it is a classical cipher and the apps label it as such,
- weak master passwords or passphrases chosen by the user.

## How SecureCipher protects data

- Text and files: AES-256-GCM; passphrases go through scrypt (N=2^17, r=8, p=1) with a random salt.
- RSA: OAEP (SHA-256) for encryption and PSS signatures; private keys can be passphrase-protected.
- Vault: a random vault key, wrapped with a key derived from the master password by scrypt; each
  entry is sealed with AES-256-GCM and bound to its account and id. Backups stay encrypted.
- Phone and web app: everything runs offline in one file with a strict Content-Security-Policy
  (`connect-src 'none'`). The Android app has no internet permission, blocks screenshots, and keeps
  the fingerprint-unlock key in the phone's hardware-backed keystore.
