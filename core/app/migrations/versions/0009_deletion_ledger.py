"""Minimal deletion ledger holding only content hash, time and stage results (Step 11b)."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_deletion_ledger"
down_revision: str | None = "0008_memory_governance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "deletion_receipts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("stages", sa.JSON(), nullable=False),
    )
    op.create_index("ix_deletion_receipts_content_hash", "deletion_receipts", ["content_hash"])
    op.create_index("ix_deletion_receipts_deleted_at", "deletion_receipts", ["deleted_at"])
    op.create_index("ix_deletion_receipts_status", "deletion_receipts", ["status"])


def downgrade() -> None:
    op.drop_index("ix_deletion_receipts_status", table_name="deletion_receipts")
    op.drop_index("ix_deletion_receipts_deleted_at", table_name="deletion_receipts")
    op.drop_index("ix_deletion_receipts_content_hash", table_name="deletion_receipts")
    op.drop_table("deletion_receipts")