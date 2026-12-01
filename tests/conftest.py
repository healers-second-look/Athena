"""Pytest hooks for the whole suite."""

from __future__ import annotations

import os


def pytest_configure(config):
    del config
    # Sandbox-friendly scrypt cost unless the environment already chose one.
    os.environ.setdefault("ATHENA_PASSWORD_SCRYPT_N", "16384")
