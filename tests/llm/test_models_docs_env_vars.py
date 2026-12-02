"""Every ATHENA_* env var named in model docs must appear in src/ or validation/."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DOC_PATHS = (
    REPO_ROOT / "docs" / "models.md",
    REPO_ROOT / "docs" / "ingestion.md",
)


@pytest.fixture(scope="module")
def doc_env_vars() -> set[str]:
    found: set[str] = set()
    for path in DOC_PATHS:
        text = path.read_text(encoding="utf-8")
        found.update(re.findall(r"`(ATHENA_[A-Z0-9_]+)`", text))
    return found


@pytest.mark.parametrize("path", DOC_PATHS, ids=lambda p: p.name)
def test_doc_exists(path: Path):
    assert path.is_file(), f"{path} must exist"


def test_doc_env_vars_exist_in_codebase(doc_env_vars: set[str]):
    assert doc_env_vars, "docs should list ATHENA_* env vars in backticks"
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
    assert missing == [], f"env vars in docs missing from src/ or validation/: {missing}"
