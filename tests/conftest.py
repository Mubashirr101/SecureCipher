import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from securecipher.core import keys


@pytest.fixture(autouse=True)
def fast_scrypt(monkeypatch):
    """Use a cheap scrypt cost in tests (the real cost is tested once separately)."""
    monkeypatch.setattr(keys, "SCRYPT_N", 2 ** 10)
