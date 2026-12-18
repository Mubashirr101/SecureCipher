# SecureCipher

<p align="center"><img src="securecipher/resources/app_icon.png" width="96" alt="SecureCipher logo"></p>

Hey there! 👋 Thanks for checking out **SecureCipher**! I'm *Mubashir Shaikh*, the sole developer behind this project.

As a bit of a cybersecurity nut myself, I wanted to create a tool that prioritizes user privacy and security.
With SecureCipher you can encrypt and decrypt text and files, hide messages inside images using steganography, and keep your passwords in an encrypted vault.

Many similar tools are command-line based and aimed at Linux users. SecureCipher is a friendly desktop app for Windows, so that even less tech-savvy people can confidently protect their sensitive information.
Happy encrypting!! 🔒

## ⬇️ Download

**[Download SecureCipher.exe](https://github.com/Mubashirr101/securecipher/releases/latest/download/SecureCipher.exe)** (Windows 10/11, 64-bit). No installation: download it and double-click.

> The app isn't code-signed yet, so Windows SmartScreen may show "Windows protected your PC".
> Click **More info → Run anyway**. Each release also has a `SecureCipher.exe.sha256` checksum.

All releases: [Releases page](https://github.com/Mubashirr101/securecipher/releases).

## Features

| | |
|---|---|
| **Text encryption** | AES-256-GCM with a passphrase or a generated key; RSA public-key encryption with signatures; the classic Vigenère cipher for learning |
| **File encryption** | Files of any size, drag & drop, progress bar. Wrong keys and tampering are detected; nothing is overwritten or deleted without asking |
| **Steganography** | Hide a message inside an image, optionally encrypted with a password |
| **Password vault** | Encrypted vault with a master password, search, notes, password generator, strength meter, auto-lock and clipboard auto-clear |
| **Themes** | Dark and light |

Everything runs locally: nothing is ever sent over the internet.

## Screenshots

**Home**
![Home page](img/home.png)

**Text encryption**
![Text encryption](img/text.png)

**File encryption**
![File encryption](img/files.png)

**Steganography**
![Steganography](img/steganography.png)

**Password vault**
![Password vault](img/vault.png)

**Light theme**
![Text encryption, light theme](img/text_light.png)
![Password vault, light theme](img/vault_light.png)

## How it protects your data

| Feature | Design |
|---|---|
| Text | AES-256-GCM (authenticated encryption): a wrong key or any modification is detected. Passphrases are stretched with **scrypt** (N=2¹⁷, r=8) and a random salt. |
| RSA | Hybrid encryption: a random AES-256-GCM key encrypts the message and **RSA-OAEP (SHA-256)** wraps it, so messages can be any length. Optional **RSA-PSS** signatures prove the sender. 3072-bit keys by default; private keys can be passphrase-protected. |
| Files | Streamed in 1 MiB chunks with AES-256-GCM. Each chunk is bound to its position and the last chunk is flagged, so reordering, removal or truncation is detected. Output is written to a temporary file and only moved into place on success. |
| Steganography | LSB embedding (via `stegano`). With a password, the message is encrypted first (same as Text). Output is always PNG, because JPEG compression would destroy the hidden bits. |
| Vault | The master password goes through scrypt to give an *auth key* (only its SHA-256 is stored) and a *wrap key* that decrypts a random vault key. Every entry (site, username, password, notes) is encrypted with AES-256-GCM and bound to its id. Login runs in constant time, repeated failures are throttled, the vault auto-locks after inactivity, and copied passwords are cleared from the clipboard. The vault file lives in `%APPDATA%\SecureCipher`. |

There is no password recovery: if you forget a passphrase or the master password, the data cannot be decrypted. That is the point!

### Coming from SecureCipher 1.x?

- Text encrypted with 1.x AES, RSA messages and `.encrypted` files from 1.x can still be decrypted with the same keys.
- Import your old vault from **Password vault → More → Import from SecureCipher 1.x** using your old `password_manager.db` and `secret.key`. Afterwards, delete those two old files: 1.x stored them unprotected.
- The 1.x source code is still on the [`main`](https://github.com/Mubashirr101/securecipher/tree/main) branch.

## Run from source

Requires Python 3.11 or newer.

```bash
git clone -b v2 https://github.com/Mubashirr101/securecipher.git
cd securecipher
pip install -r requirements.txt
python SecureCipher.py
```

## Build the .exe yourself

```bash
pip install -r requirements-dev.txt
pyinstaller packaging/SecureCipher.spec
# -> dist/SecureCipher.exe
```

Releases are built automatically by GitHub Actions (`.github/workflows/build.yml`) on a Windows runner: tests run first, the built executable is smoke-tested, and publishing a GitHub Release (or pushing a `v*` tag) attaches the exe to that release.

## Tests

```bash
pip install -r requirements-dev.txt
QT_QPA_PLATFORM=offscreen python -m pytest tests
```

`tests/test_core.py` covers the cryptography (round-trips, wrong keys, tampering, truncation, 1.x compatibility). `tests/test_ui.py` drives every page headlessly.

## Project layout

```
SecureCipher.py            launcher
securecipher/
  core/                    cryptography, no GUI code (text, rsa, files, stego, vault, keys)
  ui/                      PySide6 interface (app window, theme, widgets, pages/)
  resources/               icons and fonts
packaging/                 PyInstaller spec and release notes
tests/                     pytest suite
```

## 📄 License

**SecureCipher** is licensed under the terms of the [GNU General Public License v3.0 (GPL-3.0)](https://www.gnu.org/licenses/gpl-3.0.en.html).

This license permits users to:

- **Use** the software for any purpose.
- **Study** how the software works and adapt it to their needs.
- **Distribute** copies of the original software.
- **Modify** and distribute modified versions under the same license terms.

**Key conditions:**

- Any distribution of this software, whether modified or unmodified, must include the source code or a means to obtain it.
- Modified versions must also be licensed under GPL-3.0.
- Proper credit must be given to the original authors.

By using this software, you agree to the terms and conditions of the GPL-3.0 license.
