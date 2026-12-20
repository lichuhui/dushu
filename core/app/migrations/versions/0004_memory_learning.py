"""Conversation memory modes, learning consent/jobs, explicit saves and conflict facts (Step 07)."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_memory_learning"
down_revision: str | None = "0003_retrieval_continuity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "memory_consents",
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("learning_consent", sa.Boolean(), nullable=False),
        sa.Column("consent_version", sa.Integer(), nullable=False),
        sa.Column("granted_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )

    op.create_table(
        "memory_sessions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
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
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_memory_sessions_user_id", "memory_sessions", ["user_id"])
    op.create_index("ix_memory_sessions_project_id", "memory_sessions", ["project_id"])
    op.create_index("ix_memory_sessions_dataset_id", "memory_sessions", ["dataset_id"])
    op.create_index("ix_memory_sessions_expires_at", "memory_sessions", ["expires_at"])

    op.create_table(
        "memory_session_messages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "memory_session_id",
            sa.String(length=36),
            sa.ForeignKey("memory_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("citation_ids", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_memory_session_messages_memory_session_id",
        "memory_session_messages",
        ["memory_session_id"],
    )

    op.create_table(
        "memory_entries",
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
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("fact_key", sa.String(length=120), nullable=True),
        sa.Column("supersedes_id", sa.String(length=36), nullable=True),
        sa.Column("superseded_by_id", sa.String(length=36), nullable=True),
        sa.Column("conflict_with_ids", sa.JSON(), nullable=False),
        sa.Column("origin", sa.String(length=24), nullable=False),
        sa.Column("source_document_id", sa.String(length=36), nullable=True),
        sa.Column("source_chunk_id", sa.String(length=36), nullable=True),
        sa.Column("source_version", sa.Integer(), nullable=True),
        sa.Column("source_learning_job_id", sa.String(length=36), nullable=True),
        sa.Column("confirmed_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("source_learning_job_id", name="uq_memory_learning_job"),
    )
    op.create_index("ix_memory_entries_user_id", "memory_entries", ["user_id"])
    op.create_index("ix_memory_entries_project_id", "memory_entries", ["project_id"])
    op.create_index("ix_memory_entries_dataset_id", "memory_entries", ["dataset_id"])
    op.create_index("ix_memory_entries_fact_key", "memory_entries", ["fact_key"])
    op.create_index("ix_memory_entries_created_at", "memory_entries", ["created_at"])

    op.create_table(
        "memory_save_previews",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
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
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("fact_key", sa.String(length=120), nullable=True),
        sa.Column("source_chunk_id", sa.String(length=36), nullable=True),
        sa.Column("source_version", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("entry_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_memory_save_previews_user_id", "memory_save_previews", ["user_id"])
    op.create_index("ix_memory_save_previews_project_id", "memory_save_previews", ["project_id"])
    op.create_index("ix_memory_save_previews_dataset_id", "memory_save_previews", ["dataset_id"])

    op.create_table(
        "learning_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "memory_session_id",
            sa.String(length=36),
            sa.ForeignKey("memory_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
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
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("consent_version", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("error_category", sa.String(length=64), nullable=True),
        sa.Column("output_memory_ids", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("memory_session_id", name="uq_learning_session"),
    )
    op.create_index("ix_learning_jobs_memory_session_id", "learning_jobs", ["memory_session_id"])
    op.create_index("ix_learning_jobs_user_id", "learning_jobs", ["user_id"])
    op.create_index("ix_learning_jobs_project_id", "learning_jobs", ["project_id"])
    op.create_index("ix_learning_jobs_dataset_id", "learning_jobs", ["dataset_id"])
    op.create_index("ix_learning_jobs_status", "learning_jobs", ["status"])


def downgrade() -> None:
    for index in (
        "ix_learning_jobs_status",
        "ix_learning_jobs_dataset_id",
        "ix_learning_jobs_project_id",
        "ix_learning_jobs_user_id",
        "ix_learning_jobs_memory_session_id",
    ):
        op.drop_index(index, table_name="learning_jobs")
    op.drop_table("learning_jobs")
    for index in (
        "ix_memory_save_previews_dataset_id",
        "ix_memory_save_previews_project_id",
        "ix_memory_save_previews_user_id",
    ):
        op.drop_index(index, table_name="memory_save_previews")
    op.drop_table("memory_save_previews")
    for index in (
        "ix_memory_entries_created_at",
        "ix_memory_entries_fact_key",
        "ix_memory_entries_dataset_id",
        "ix_memory_entries_project_id",
        "ix_memory_entries_user_id",
    ):
        op.drop_index(index, table_name="memory_entries")
    op.drop_table("memory_entries")
    op.drop_index(
        "ix_memory_session_messages_memory_session_id", table_name="memory_session_messages"
    )
    op.drop_table("memory_session_messages")
    for index in (
        "ix_memory_sessions_expires_at",
        "ix_memory_sessions_dataset_id",
        "ix_memory_sessions_project_id",
        "ix_memory_sessions_user_id",
    ):
        op.drop_index(index, table_name="memory_sessions")
    op.drop_table("memory_sessions")
    op.drop_table("memory_consents")
