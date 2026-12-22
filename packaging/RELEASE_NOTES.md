## Download

| | |
|---|---|
| **Windows** | **[SecureCipher.exe](https://github.com/Mubashirr101/securecipher/releases/latest/download/SecureCipher.exe)**: Windows 10/11, 64-bit. No installation: download and double-click. |
| **Android** | **[SecureCipher.apk](https://github.com/Mubashirr101/securecipher/releases/latest/download/SecureCipher.apk)**: open it and allow installing from this source. |
| **Any browser / iPhone** | Open **[mubashirr101.github.io/SecureCipher](https://mubashirr101.github.io/SecureCipher/)** and choose *Add to Home Screen*. Works offline after the first visit. |
| **Portable** | **[SecureCipher.html](https://github.com/Mubashirr101/securecipher/releases/latest/download/SecureCipher.html)**: the whole app in one file. Open it in any browser, no internet needed. |

> Windows SmartScreen may say "Windows protected your PC" because the exe isn't code-signed.
> Click **More info → Run anyway**. Each download has a `.sha256` checksum to check it against.

## What's new in 2.2

**Phone**
- **Fingerprint / face unlock** for the vault (Android). Turn it on in the vault's *More* menu; the key is kept in the phone's secure hardware, and your master password still works
- **Share to SecureCipher**: share text, files or pictures from any app into SecureCipher, or open `.encrypted` files with it
- **Scan QR codes** with the camera, or from a picture

**Everywhere**
- **QR codes**: show a key, your public key or an encrypted message as a QR code to move it between devices without copying
- **Import from other password managers**: Chrome, Edge, Firefox, Safari, Bitwarden, 1Password, LastPass, KeePass/KeePassXC, Proton Pass, Dashlane and more (CSV export). Duplicates are skipped
- **Password health check**: finds weak, reused and old passwords, and opens them so you can change them
- The username is remembered on the unlock screen
- Fixed: after changing the master password in the phone app, the open vault kept using the old account details until it was locked
- Added a [security policy](https://github.com/Mubashirr101/securecipher/blob/v2/SECURITY.md) with a private way to report problems, and automatic dependency updates

## Since 2.1

SecureCipher on your phone: an Android app and an offline web app with every feature, fully offline (no internet permission at all), screenshot-blocking, and encrypted vault backups you can move between phone and PC.

## Since 2.0

A ground-up rework of SecureCipher with a new interface and much stronger security: AES-256-GCM text and file encryption with scrypt-stretched passphrases, hybrid RSA with signatures, password-protected steganography, and a fully encrypted password vault with auto-lock. Everything made with SecureCipher 1.x can still be opened, and old vaults can be imported.
