"""Memory correction provenance and encrypted export metadata (Step 11a)."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_memory_governance"
down_revision: str | None = "0007_review_snapshot"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "memory_corrections",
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
            nullable=False,
        ),
        sa.Column(
            "previous_entry_id",
            sa.String(length=36),
            sa.ForeignKey("memory_entries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "corrected_entry_id",
            sa.String(length=36),
            sa.ForeignKey("memory_entries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "corrected_by_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("source_document_id", sa.String(length=36), nullable=True),
        sa.Column("source_version", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_memory_corrections_project_id", "memory_corrections", ["project_id"])
    op.create_index("ix_memory_corrections_dataset_id", "memory_corrections", ["dataset_id"])
    op.create_index(
        "ix_memory_corrections_previous_entry_id", "memory_corrections", ["previous_entry_id"]
    )
    op.create_index(
        "ix_memory_corrections_corrected_entry_id", "memory_corrections", ["corrected_entry_id"]
    )
    op.create_index(
        "ix_memory_corrections_corrected_by_user_id",
        "memory_corrections",
        ["corrected_by_user_id"],
    )
    op.create_index("ix_memory_corrections_created_at", "memory_corrections", ["created_at"])

    op.create_table(
        "export_archives",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "requested_by_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("filename", sa.String(length=300), nullable=False),
        sa.Column("relative_path", sa.String(length=500), nullable=False),
        sa.Column("format_version", sa.String(length=32), nullable=False),
        sa.Column("algorithm", sa.String(length=64), nullable=False),
        sa.Column("kdf", sa.String(length=64), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("archive_sha256", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("manifest_counts", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_export_archives_project_id", "export_archives", ["project_id"])
    op.create_index(
        "ix_export_archives_requested_by_user_id", "export_archives", ["requested_by_user_id"]
    )
    op.create_index("ix_export_archives_created_at", "export_archives", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_export_archives_created_at", table_name="export_archives")
    op.drop_index("ix_export_archives_requested_by_user_id", table_name="export_archives")
    op.drop_index("ix_export_archives_project_id", table_name="export_archives")
    op.drop_table("export_archives")

    op.drop_index("ix_memory_corrections_created_at", table_name="memory_corrections")
    op.drop_index(
        "ix_memory_corrections_corrected_by_user_id", table_name="memory_corrections"
    )
    op.drop_index(
        "ix_memory_corrections_corrected_entry_id", table_name="memory_corrections"
    )
    op.drop_index("ix_memory_corrections_previous_entry_id", table_name="memory_corrections")
    op.drop_index("ix_memory_corrections_dataset_id", table_name="memory_corrections")
    op.drop_index("ix_memory_corrections_project_id", table_name="memory_corrections")
    op.drop_table("memory_corrections")