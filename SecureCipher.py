"""Launcher: `python SecureCipher.py` (also the PyInstaller entry point)."""

import sys

from securecipher.ui.app import main

if __name__ == "__main__":
    sys.exit(main())
