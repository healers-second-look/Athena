"""Intake tables: source documents and proposed events (patient-schema P1).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-01

Hand-written to match case/models.py exactly.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "source_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("cases.id"),
            nullable=False,
        ),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("document_type", sa.Text, nullable=True),
        sa.Column("content_sha256", sa.Text, nullable=False),
        sa.Column("deid_text", sa.Text, nullable=True),
        sa.Column("deid_version", sa.Text, nullable=False),
        sa.Column("redaction_counts", postgresql.JSONB, nullable=False),
        sa.Column("page_offsets", postgresql.JSONB, nullable=True),
        sa.Column("ocr_pages", postgresql.JSONB, nullable=True),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("status_detail", sa.Text, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.UniqueConstraint("case_id", "content_sha256", name="uq_source_doc_sha"),
    )
    op.create_table(
        "proposed_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("cases.id"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("source_documents.id"),
            nullable=False,
        ),
        sa.Column("event_type", sa.Text, nullable=False),
        sa.Column("payload", postgresql.JSONB, nullable=False),
        sa.Column("field_confidences", postgresql.JSONB, nullable=False),
        sa.Column("evidence_spans", postgresql.JSONB, nullable=False),
        sa.Column("extractor", sa.Text, nullable=False),
        sa.Column("generator_version", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("conflict", postgresql.JSONB, nullable=True),
        sa.Column("duplicate_of", sa.Text, nullable=True),
        sa.Column("reviewer_note", sa.Text, nullable=True),
        sa.Column(
            "committed_event_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("case_events.id"),
            nullable=True,
        ),
        sa.Column("occurred_on", sa.String(10), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("decided_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )
    op.create_table(
        "proposal_edits",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "proposal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("proposed_events.id"),
            nullable=False,
        ),
        sa.Column("field", sa.Text, nullable=False),
        sa.Column("old_value", postgresql.JSONB, nullable=False),
        sa.Column("new_value", postgresql.JSONB, nullable=False),
        sa.Column("input_mode", sa.Text, nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("proposal_edits")
    op.drop_table("proposed_events")
    op.drop_table("source_documents")
