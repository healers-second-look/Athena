"""Pytest wrapper for validation/e2e_workspace.py (live API)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "validation" / "e2e_workspace.py"

pytestmark = pytest.mark.integration

REQUIRED = ("ATHENA_E2E_BASE_URL", "ATHENA_E2E_EMAIL", "ATHENA_E2E_PASSWORD")


@pytest.fixture(scope="module")
def e2e_env() -> dict[str, str]:
    missing = [k for k in REQUIRED if not os.environ.get(k, "").strip()]
    if missing:
        pytest.skip(f"missing env for workspace e2e: {', '.join(missing)}")
    return {k: os.environ[k].strip() for k in REQUIRED}


def test_workspace_e2e_script(e2e_env: dict[str, str]) -> None:
    env = {**os.environ, **e2e_env}
    proc = subprocess.run(
        [sys.executable, str(SCRIPT)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
