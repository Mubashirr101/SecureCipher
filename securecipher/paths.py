"""Locations of bundled resources and of the user's data."""

import os
import sys

from . import APP_NAME


def resource_path(*parts: str) -> str:
    """Path to a bundled resource, both from source and inside a PyInstaller build."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, "securecipher", "resources", *parts)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", *parts)


def data_dir() -> str:
    """Per-user folder for the vault database (never the program folder)."""
    override = os.environ.get("SECURECIPHER_DATA_DIR")
    if override:
        path = override
    elif sys.platform == "win32":
        path = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
    elif sys.platform == "darwin":
        path = os.path.expanduser(f"~/Library/Application Support/{APP_NAME}")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
        path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def vault_path() -> str:
    return os.path.join(data_dir(), "vault.db")
