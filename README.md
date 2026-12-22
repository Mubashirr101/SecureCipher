# SecureCipher

<p align="center"><img src="securecipher/resources/app_icon.png" width="96" alt="SecureCipher logo"></p>

Hey there! 👋 Thanks for checking out **SecureCipher**! I'm *Mubashir Shaikh*, the sole developer behind this project.

As a bit of a cybersecurity nut myself, I wanted to create a tool that prioritizes user privacy and security.
With SecureCipher you can encrypt and decrypt text and files, hide messages inside images using steganography, and keep your passwords in an encrypted vault.

Many similar tools are command-line based and aimed at Linux users. SecureCipher is a friendly app for Windows, Android and any browser, so that even less tech-savvy people can confidently protect their sensitive information.
Happy encrypting!! 🔒

## ✨ SecureCipher 2: new and improved

SecureCipher began as my **third-year final year project**. This is its continuation: the same app and the same idea, rebuilt from the ground up.

| | Original (final year project) | SecureCipher 2 |
|---|---|---|
| **Runs on** | Windows (Python app) | Windows, Android, and any browser, fully offline |
| **Encryption** | AES (Fernet), RSA, Vigenère | AES-256-GCM with scrypt-stretched passphrases, RSA with signatures, Vigenère |
| **Password vault** | Password manager with a login | Vault encrypted with your master password, auto-lock, fingerprint unlock, encrypted backups, health check, import from other password managers |
| **Extras** | Steganography, dark & light themes | All of that, plus QR codes for keys, sharing from other apps, and a redesigned interface |

Everything made with the original still opens in SecureCipher 2, and old vaults can be imported (see [Coming from SecureCipher 1.x](#coming-from-securecipher-1x)).

> 🎓 **The original final year project is preserved, exactly as I wrote it by hand.**
> **[Visit the original SecureCipher →](https://github.com/Mubashirr101/SecureCipher/tree/main)** (the `main` branch, with its own README and screenshots)

## ⬇️ Download

**[Download SecureCipher.exe](https://github.com/Mubashirr101/securecipher/releases/latest/download/SecureCipher.exe)** (Windows 10/11, 64-bit). No installation: download it and double-click.

> The app isn't code-signed yet, so Windows SmartScreen may show "Windows protected your PC".
> Click **More info → Run anyway**. Each release also has a `SecureCipher.exe.sha256` checksum.

### 📱 On your phone

| | |
|---|---|
| **Android app** | **[Download SecureCipher.apk](https://github.com/Mubashirr101/securecipher/releases/latest/download/SecureCipher.apk)**, open it and allow "install from this source". The app has **no internet permission**, so Android itself guarantees nothing leaves the phone. It also blocks screenshots. |
| **Any phone or browser** | Open **[mubashirr101.github.io/SecureCipher](https://mubashirr101.github.io/SecureCipher/)** and choose *Add to Home Screen* / *Install*. After the first visit it works completely offline (iPhone included). |
| **Portable, no install** | **[Download SecureCipher.html](https://github.com/Mubashirr101/securecipher/releases/latest/download/SecureCipher.html)**: the whole app in one file. Keep it on a USB stick or in your files and open it in any browser, even with no internet. |

Text, files and hidden-image messages are interchangeable between the phone, web and Windows versions. Each device keeps its own vault. To move or sync it, use **More → Export backup** on one device (phone or PC), then on the other choose **Restore from a backup** on the vault's unlock screen, or **More → Import entries from a backup** to merge it into a vault you already have there. Backups stay encrypted with your master password, and entries already in the vault are skipped, so importing again never creates duplicates.

All releases: [Releases page](https://github.com/Mubashirr101/securecipher/releases).

## Features

| | |
|---|---|
| **Text encryption** | AES-256-GCM with a passphrase or a generated key; RSA public-key encryption with signatures; the classic Vigenère cipher for learning |
| **QR codes** | Show a key, a public key or an encrypted message as a QR code, and scan it with the phone app's camera (or from a picture) |
| **File encryption** | One file, several, or a whole folder (packed into a single encrypted file that also hides the names). Any size on the desktop, drag & drop, progress bar. Wrong keys and tampering are detected; nothing is overwritten or deleted without asking |
| **Steganography** | Hide a message inside an image, optionally encrypted with a password |
| **Password vault** | Encrypted vault with a master password, search, notes, password generator, strength meter, auto-lock, clipboard auto-clear, and encrypted backups you can move between PC and phone |
| **Password health & import** | Finds weak, reused and old passwords; imports the CSV exports of Chrome, Firefox, Safari, Bitwarden, 1Password, LastPass, KeePass, Proton Pass and others |
| **Fingerprint unlock** | On Android, unlock the vault with your fingerprint or face; the key never leaves the phone's secure hardware |
| **Share to SecureCipher** | On Android, share text, images or any number of files from any app straight into SecureCipher, or open `.encrypted` files with it |
| **Themes** | Dark and light |

Everything runs locally: nothing is ever sent over the internet.

## Screenshots

### On your phone

| Home | Several files at once | Password vault | Password health | QR codes |
|---|---|---|---|---|
| <img src="fastlane/metadata/android/en-US/images/phoneScreenshots/1-home.png" width="180" alt="Home"> | <img src="fastlane/metadata/android/en-US/images/phoneScreenshots/3-files.png" width="180" alt="Several files at once"> | <img src="fastlane/metadata/android/en-US/images/phoneScreenshots/4-vault.png" width="180" alt="Password vault"> | <img src="fastlane/metadata/android/en-US/images/phoneScreenshots/6-health.png" width="180" alt="Password health"> | <img src="fastlane/metadata/android/en-US/images/phoneScreenshots/7-qr.png" width="180" alt="A key as a QR code"> |

### On your computer

**Home**
![Home page](img/home.png)

**Text encryption**
![Text encryption](img/text.png)

**File encryption: a file, several, or a whole folder**
![File encryption](img/files.png)

**Steganography**
![Steganography](img/steganography.png)

**Password vault**
![Password vault](img/vault.png)

**Password health check**

<img src="img/health.png" width="560" alt="Password health check">

**Light theme**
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
- The 1.x source code, my original final year project, is kept unchanged on the [`main`](https://github.com/Mubashirr101/SecureCipher/tree/main) branch.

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

`tests/test_core.py` covers the cryptography (round-trips, wrong keys, tampering, truncation, 1.x compatibility). `tests/test_ui.py` drives every page headlessly. `tests/test_web_compat.py` checks that the web app and the desktop app read each other's files (needs Node.js).

The web app has a browser test that drives every feature in a phone-sized Chromium:

```bash
python web/build.py          # -> web/dist/ (index.html, SecureCipher.html, offline files)
npm install --no-save playwright && npx playwright install chromium
node web/tests/e2e.cjs
```

## Web and Android builds

`web/src/` holds the phone-first web app: plain JavaScript using the browser's built-in WebCrypto (plus the vendored `scrypt-js` (MIT), `qrcode-generator` (MIT) and `jsQR` (Apache-2.0)), with no frameworks and no network access. `web/build.py` (Python standard library only) inlines everything into a single HTML file whose Content-Security-Policy pins each script by hash and forbids all network connections.

`android/` is a small native wrapper that serves that same file from inside the APK. CI builds it with Gradle, verifies the signature and that it requests no INTERNET permission, then launches it on an Android emulator to check that it starts cleanly. To build it yourself: run `python web/build.py`, copy `web/dist/index.html` to `android/app/build/webapp/`, then `gradle -p android assembleRelease` (Android SDK, JDK 17 and Gradle 9.6 required).

The APK is reproducible: CI rebuilds it from a clean copy and checks that the result matches the signed one. `packaging/screenshots.py` and `packaging/screenshots.cjs` retake the screenshots with demo data, and `packaging/fdroid/` holds the F-Droid build recipe.

## Project layout

```
SecureCipher.py            launcher
securecipher/
  core/                    cryptography, no GUI code (text, rsa, files, stego, vault, keys)
  ui/                      PySide6 interface (app window, theme, widgets, pages/)
  resources/               icons and fonts
packaging/                 PyInstaller spec, release notes, screenshot scripts, F-Droid recipe
fastlane/                  app store texts and phone screenshots
tests/                     pytest suite
web/                       phone/browser app (src/, build.py, tests/)
android/                   Android wrapper for the web app
```

## Security

Found a security problem? Please report it privately: see [SECURITY.md](SECURITY.md).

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
