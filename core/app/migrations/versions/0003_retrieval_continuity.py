"""Project continuation state, metadata-only answer records and feedback (Step 06)."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_retrieval_continuity"
down_revision: str | None = "0002_document_imports"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "continuity_items",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dataset_id",
            sa.String(length=36),
            sa.ForeignKey("datasets.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("text", sa.String(length=2000), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("source_document_id", sa.String(length=36), nullable=True),
        sa.Column("source_chunk_id", sa.String(length=36), nullable=True),
        sa.Column("superseded_by_id", sa.String(length=36), nullable=True),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_continuity_items_project_id", "continuity_items", ["project_id"])
    op.create_index("ix_continuity_items_dataset_id", "continuity_items", ["dataset_id"])

    op.create_table(
        "answer_records",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dataset_id",
            sa.String(length=36),
            sa.ForeignKey("datasets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("query_hash", sa.String(length=64), nullable=False),
        sa.Column("route", sa.String(length=24), nullable=False),
        sa.Column("degraded", sa.Boolean(), nullable=False),
        sa.Column("citation_ids", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_answer_records_project_id", "answer_records", ["project_id"])
    op.create_index("ix_answer_records_dataset_id", "answer_records", ["dataset_id"])
    op.create_index("ix_answer_records_created_at", "answer_records", ["created_at"])

    op.create_table(
        "answer_feedback",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "answer_id",
            sa.String(length=36),
            sa.ForeignKey("answer_records.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("rating", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("answer_id", "user_id", name="uq_answer_feedback_user"),
    )
    op.create_index("ix_answer_feedback_answer_id", "answer_feedback", ["answer_id"])


def downgrade() -> None:
    op.drop_index("ix_answer_feedback_answer_id", table_name="answer_feedback")
    op.drop_table("answer_feedback")
    op.drop_index("ix_answer_records_created_at", table_name="answer_records")
    op.drop_index("ix_answer_records_dataset_id", table_name="answer_records")
    op.drop_index("ix_answer_records_project_id", table_name="answer_records")
    op.drop_table("answer_records")
    op.drop_index("ix_continuity_items_dataset_id", table_name="continuity_items")
    op.drop_index("ix_continuity_items_project_id", table_name="continuity_items")
    op.drop_table("continuity_items")
