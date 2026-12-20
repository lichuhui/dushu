"""Task snapshots, review findings and accepted-version adoption (Step 10)."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_review_snapshot"
down_revision: str | None = "0006_tasks_messages"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "datasets",
        sa.Column("is_ephemeral", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "task_snapshots",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "task_id",
            sa.String(length=36),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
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
        sa.Column("article_document_id", sa.String(length=36), nullable=False),
        sa.Column("article_title", sa.String(length=300), nullable=False),
        sa.Column("article_version_number", sa.Integer(), nullable=False),
        sa.Column("article_content_hash", sa.String(length=64), nullable=False),
        sa.Column("article_snapshot_document_id", sa.String(length=36), nullable=False),
        sa.Column("article_snapshot_version_id", sa.String(length=36), nullable=False),
        sa.Column("reference_document_ids", sa.JSON(), nullable=False),
        sa.Column("references", sa.JSON(), nullable=False),
        sa.Column("retention_policy", sa.String(length=32), nullable=False),
        sa.Column(
            "created_by_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("purged_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("task_id", name="uq_task_snapshot_task"),
    )
    op.create_index("ix_task_snapshots_task_id", "task_snapshots", ["task_id"])
    op.create_index("ix_task_snapshots_project_id", "task_snapshots", ["project_id"])
    op.create_index("ix_task_snapshots_created_at", "task_snapshots", ["created_at"])

    op.create_table(
        "review_findings",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "task_id",
            sa.String(length=36),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("location", sa.String(length=300), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("suggestion", sa.Text(), nullable=True),
        sa.Column("evidence_ids", sa.JSON(), nullable=False),
        sa.Column("verification_status", sa.String(length=24), nullable=False),
        sa.Column("decision", sa.String(length=16), nullable=False),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column(
            "decided_by_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_review_findings_task_id", "review_findings", ["task_id"])
    op.create_index("ix_review_findings_severity", "review_findings", ["severity"])
    op.create_index("ix_review_findings_decision", "review_findings", ["decision"])
    op.create_index("ix_review_findings_created_at", "review_findings", ["created_at"])

    op.create_table(
        "task_adoptions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "task_id",
            sa.String(length=36),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            sa.String(length=36),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("base_hash", sa.String(length=64), nullable=False),
        sa.Column("new_version_id", sa.String(length=36), nullable=False),
        sa.Column("new_version_number", sa.Integer(), nullable=False),
        sa.Column("new_hash", sa.String(length=64), nullable=False),
        sa.Column("accepted_finding_ids", sa.JSON(), nullable=False),
        sa.Column(
            "actor_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "assignee_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("task_id", name="uq_task_adoption_task"),
    )
    op.create_index("ix_task_adoptions_task_id", "task_adoptions", ["task_id"])
    op.create_index("ix_task_adoptions_document_id", "task_adoptions", ["document_id"])
    op.create_index("ix_task_adoptions_created_at", "task_adoptions", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_task_adoptions_created_at", table_name="task_adoptions")
    op.drop_index("ix_task_adoptions_document_id", table_name="task_adoptions")
    op.drop_index("ix_task_adoptions_task_id", table_name="task_adoptions")
    op.drop_table("task_adoptions")

    op.drop_index("ix_review_findings_created_at", table_name="review_findings")
    op.drop_index("ix_review_findings_decision", table_name="review_findings")
    op.drop_index("ix_review_findings_severity", table_name="review_findings")
    op.drop_index("ix_review_findings_task_id", table_name="review_findings")
    op.drop_table("review_findings")

    op.drop_index("ix_task_snapshots_created_at", table_name="task_snapshots")
    op.drop_index("ix_task_snapshots_project_id", table_name="task_snapshots")
    op.drop_index("ix_task_snapshots_task_id", table_name="task_snapshots")
    op.drop_table("task_snapshots")
    op.drop_column("datasets", "is_ephemeral")