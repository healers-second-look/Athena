"""Doctor workspace: case seen, page images, ask-athena threads.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "case_seen",
        sa.Column(
            "staff_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("staff_accounts.id"),
            primary_key=True,
        ),
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("cases.id"),
            primary_key=True,
        ),
        sa.Column("seen_at", sa.TIMESTAMP(timezone=True), nullable=False),
    )
    op.add_column(
        "source_documents",
        sa.Column("page_image_refusals", postgresql.JSONB, nullable=True),
    )
    op.create_table(
        "source_document_pages",
        sa.Column(
            "document_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("source_documents.id"),
            primary_key=True,
        ),
        sa.Column("page_number", sa.Integer, primary_key=True),
        sa.Column("media_type", sa.Text, nullable=False),
        sa.Column("image", sa.LargeBinary, nullable=False),
        sa.Column("width", sa.Integer, nullable=False),
        sa.Column("height", sa.Integer, nullable=False),
        sa.Column("coord_scale", sa.Float, nullable=False),
        sa.Column("mask_version", sa.Text, nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
    )
    op.create_table(
        "case_threads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("cases.id"),
            nullable=False,
        ),
        sa.Column(
            "staff_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("staff_accounts.id"),
            nullable=True,
        ),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
    )
    op.create_index("ix_case_threads_case_id", "case_threads", ["case_id"])
    op.create_table(
        "case_thread_turns",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "thread_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("case_threads.id"),
            nullable=False,
        ),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("claims", postgresql.JSONB, nullable=True),
        sa.Column("dropped_count", sa.Integer, nullable=True),
        sa.Column("refusal", sa.Text, nullable=True),
        sa.Column("sources", postgresql.JSONB, nullable=True),
        sa.Column("trace_id", sa.Text, nullable=True),
        sa.Column("model_profile", sa.Text, nullable=True),
        sa.Column("cost_usd", sa.Float, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
    )
    op.create_index("ix_case_thread_turns_thread_id", "case_thread_turns", ["thread_id"])


def downgrade() -> None:
    op.drop_index("ix_case_thread_turns_thread_id", table_name="case_thread_turns")
    op.drop_table("case_thread_turns")
    op.drop_index("ix_case_threads_case_id", table_name="case_threads")
    op.drop_table("case_threads")
    op.drop_table("source_document_pages")
    op.drop_column("source_documents", "page_image_refusals")
    op.drop_table("case_seen")
