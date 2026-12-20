"""Encrypted backup snapshot metadata and retention (Step 12a)."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_backup_snapshots"
down_revision: str | None = "0009_deletion_ledger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "backup_snapshots",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("relative_path", sa.String(length=512), nullable=True),
        sa.Column("archive_sha256", sa.String(length=64), nullable=True),
        sa.Column("byte_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("manifest_counts", sa.JSON(), nullable=False),
        sa.Column("error_category", sa.String(length=64), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_backup_snapshots_kind", "backup_snapshots", ["kind"])
    op.create_index("ix_backup_snapshots_status", "backup_snapshots", ["status"])
    op.create_index("ix_backup_snapshots_created_at", "backup_snapshots", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_backup_snapshots_created_at", table_name="backup_snapshots")
    op.drop_index("ix_backup_snapshots_status", table_name="backup_snapshots")
    op.drop_index("ix_backup_snapshots_kind", table_name="backup_snapshots")
    op.drop_table("backup_snapshots")