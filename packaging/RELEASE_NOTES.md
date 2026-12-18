## Download

**[SecureCipher.exe](https://github.com/Mubashirr101/securecipher/releases/latest/download/SecureCipher.exe)**: Windows 10/11, 64-bit. No installation needed: download and double-click.

> Windows SmartScreen may say "Windows protected your PC" because the app isn't code-signed.
> Click **More info → Run anyway**. You can check the download against `SecureCipher.exe.sha256`.

## What's new in 2.0

A ground-up rework of SecureCipher with a new interface and much stronger security.

**Security**
- Text encryption uses AES-256-GCM (authenticated) and accepts passphrases (stretched with scrypt) or generated keys
- RSA uses hybrid encryption, so messages of any length work, with optional signatures and passphrase-protected private keys
- File encryption streams files of any size and detects wrong keys, tampering and truncation; nothing is overwritten or deleted without asking
- Steganography can encrypt the hidden message with a password; output is always lossless PNG
- The password vault now encrypts everything (site, username, password, notes) with a key derived from your master password; it auto-locks and clears copied passwords from the clipboard

**Interface**
- New sidebar layout with dark and light themes, drag-and-drop files, progress bars, password generator and strength meter

**Compatibility**
- Text, RSA messages and files encrypted with SecureCipher 1.x can still be decrypted
- Old 1.x vaults can be imported (Password vault → More → Import from SecureCipher 1.x)
