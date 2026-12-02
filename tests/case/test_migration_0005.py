"""Migration 0005 columns match SQLAlchemy models."""

from __future__ import annotations

import re
from pathlib import Path

from secondlook.case.models import ProposalEdit, ProposedEvent, SourceDocument


def test_migration_matches_source_document_model():
    """Every SourceDocument column is created by 0005 or a later migration."""
    versions = Path(__file__).parents[2] / "migrations" / "versions"
    declared: set[str] = set()
    for migration in sorted(versions.glob("00*.py")):
        if migration.name < "0005":
            continue
        declared |= set(
            re.findall(r'sa\.Column\(\s*"(\w+)"', migration.read_text(encoding="utf-8"))
        )
    model_cols = {c.name for c in SourceDocument.__table__.columns}
    assert model_cols <= declared


def test_migration_matches_proposal_tables():
    migration = Path(__file__).parents[2] / "migrations" / "versions" / "0005_intake_tables.py"
    text = migration.read_text(encoding="utf-8")
    for model in (ProposedEvent, ProposalEdit):
        for col in model.__table__.columns:
            assert f'"{col.name}"' in text
