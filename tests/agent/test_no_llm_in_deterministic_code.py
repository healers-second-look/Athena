"""Deterministic packages must not import LLM adapter modules."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def test_importing_agent_tools_does_not_load_llm_adapters():
    root = Path(__file__).resolve().parents[2]
    script = """
import os, sys
cwd = os.environ["ATHENA_WORKTREE"]
sys.path = [p for p in sys.path if 'athena/Athena/src' not in p and p not in ('', cwd)]
sys.path.insert(0, cwd + '/src')
import secondlook
secondlook.__path__ = [cwd + '/src/secondlook']

forbidden = (
    'secondlook.llm.adapters',
    'secondlook.llm.registry',
    'secondlook.llm.adapters.anthropic',
    'secondlook.llm.adapters.openai_compat',
    'anthropic',
)
import secondlook.agent.tools  # noqa: F401
import secondlook.case.diff  # noqa: F401
import secondlook.case.assumptions  # noqa: F401
import secondlook.retrieval  # noqa: F401
import secondlook.ingest.convert  # noqa: F401
import secondlook.ingest.deid  # noqa: F401
import secondlook.ingest.fhir  # noqa: F401
import secondlook.ingest.structured  # noqa: F401
for name in forbidden:
    assert name not in sys.modules, name
assert not any(m.startswith('anthropic.') for m in sys.modules)
"""
    env = {**os.environ, "ATHENA_WORKTREE": str(root)}
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        cwd=root,
        env=env,
    )
    assert result.returncode == 0, result.stderr or result.stdout
