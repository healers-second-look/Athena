"""Every ATHENA_* env var named in docs/models.md must appear in src/ or validation/."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
MODELS_DOC = REPO_ROOT / "docs" / "models.md"


@pytest.fixture(scope="module")
def doc_env_vars() -> set[str]:
    text = MODELS_DOC.read_text(encoding="utf-8")
    return set(re.findall(r"`(ATHENA_[A-Z0-9_]+)`", text))


def test_models_doc_exists():
    assert MODELS_DOC.is_file(), "docs/models.md must exist"


def test_doc_env_vars_exist_in_codebase(doc_env_vars: set[str]):
    assert doc_env_vars, "docs/models.md should list env vars in backticks"
    search_roots = [REPO_ROOT / "src", REPO_ROOT / "validation"]
    missing: list[str] = []
    for name in sorted(doc_env_vars):
        found = any(
            name in path.read_text(encoding="utf-8")
            for root in search_roots
            for path in root.rglob("*")
            if path.is_file() and path.suffix in {".py", ".md", ".yaml", ".yml"}
        )
        if not found:
            missing.append(name)
    assert missing == [], f"env vars in docs/models.md missing from src/ or validation/: {missing}"
