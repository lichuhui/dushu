"""Durable delegation tasks, events, messages, notifications, outbox and AI queue (Step 09)."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_tasks_messages"
down_revision: str | None = "0005_collaboration"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "task_drafts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "actor_user_id",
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
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=120), nullable=False),
        sa.Column("parsed", sa.JSON(), nullable=False),
        sa.Column("ambiguities", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("actor_user_id", "idempotency_key", name="uq_task_draft_idempotency"),
    )
    op.create_index("ix_task_drafts_actor_user_id", "task_drafts", ["actor_user_id"])
    op.create_index("ix_task_drafts_project_id", "task_drafts", ["project_id"])
    op.create_index("ix_task_drafts_status", "task_drafts", ["status"])

    op.create_table(
        "tasks",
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
            "task_input_dataset_id",
            sa.String(length=36),
            sa.ForeignKey("datasets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "creator_user_id",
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
        sa.Column(
            "on_behalf_of_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "origin_draft_id",
            sa.String(length=36),
            sa.ForeignKey("task_drafts.id", ondelete="SET NULL"),
            nullable=True,
            unique=True,
        ),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("task_type", sa.String(length=32), nullable=False),
        sa.Column("article_document_id", sa.String(length=36), nullable=True),
        sa.Column("constraints", sa.JSON(), nullable=False),
        sa.Column("checklist", sa.JSON(), nullable=False),
        sa.Column("deadline_at", sa.DateTime(), nullable=True),
        sa.Column("result_destination", sa.String(length=200), nullable=True),
        sa.Column("result_dataset_id", sa.String(length=36), nullable=True),
        sa.Column("network_permission", sa.Boolean(), nullable=False),
        sa.Column("original_edit_permission", sa.Boolean(), nullable=False),
        sa.Column("snapshot_required", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("paused_reason", sa.String(length=120), nullable=True),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        sa.Column("reviewed_by", sa.String(length=36), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("review_decision", sa.String(length=24), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("result_summary", sa.Text(), nullable=True),
        sa.Column("returned_at", sa.DateTime(), nullable=True),
        sa.Column("returned_notified_at", sa.DateTime(), nullable=True),
        sa.Column("overdue_notified_at", sa.DateTime(), nullable=True),
        sa.Column("deadline_notified_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("canceled_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_tasks_project_id", "tasks", ["project_id"])
    op.create_index("ix_tasks_dataset_id", "tasks", ["dataset_id"])
    op.create_index("ix_tasks_creator_user_id", "tasks", ["creator_user_id"])
    op.create_index("ix_tasks_assignee_user_id", "tasks", ["assignee_user_id"])
    op.create_index("ix_tasks_deadline_at", "tasks", ["deadline_at"])
    op.create_index("ix_tasks_status", "tasks", ["status"])
    op.create_index("ix_tasks_created_at", "tasks", ["created_at"])

    op.create_table(
        "task_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "task_id",
            sa.String(length=36),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", sa.String(length=120), nullable=False),
        sa.Column("from_status", sa.String(length=24), nullable=False),
        sa.Column("to_status", sa.String(length=24), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("actor_user_id", "idempotency_key", name="uq_task_event_idempotency"),
    )
    op.create_index("ix_task_events_task_id", "task_events", ["task_id"])
    op.create_index("ix_task_events_created_at", "task_events", ["created_at"])

    op.create_table(
        "task_messages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "task_id",
            sa.String(length=36),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "sender_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("attachments", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "task_id", "sender_user_id", "idempotency_key", name="uq_task_message_idempotency"
        ),
    )
    op.create_index("ix_task_messages_task_id", "task_messages", ["task_id"])
    op.create_index("ix_task_messages_created_at", "task_messages", ["created_at"])

    op.create_table(
        "task_notifications",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("task_id", sa.String(length=36), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("dedup_key", sa.String(length=200), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("read_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_task_notifications_user_id", "task_notifications", ["user_id"])
    op.create_index("ix_task_notifications_task_id", "task_notifications", ["task_id"])
    op.create_index(
        "ix_task_notifications_dedup_key", "task_notifications", ["dedup_key"], unique=True
    )
    op.create_index("ix_task_notifications_created_at", "task_notifications", ["created_at"])

    op.create_table(
        "notification_outbox",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("task_id", sa.String(length=36), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("dedup_key", sa.String(length=200), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("delivered_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.String(length=120), nullable=True),
    )
    op.create_index("ix_notification_outbox_user_id", "notification_outbox", ["user_id"])
    op.create_index(
        "ix_notification_outbox_dedup_key", "notification_outbox", ["dedup_key"], unique=True
    )
    op.create_index("ix_notification_outbox_status", "notification_outbox", ["status"])
    op.create_index("ix_notification_outbox_available_at", "notification_outbox", ["available_at"])

    op.create_table(
        "ai_task_queue",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "task_id",
            sa.String(length=36),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "ai_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "on_behalf_of_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("claimed_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("task_id", name="uq_ai_task_queue_task"),
    )
    op.create_index("ix_ai_task_queue_task_id", "ai_task_queue", ["task_id"])
    op.create_index("ix_ai_task_queue_ai_user_id", "ai_task_queue", ["ai_user_id"])
    op.create_index("ix_ai_task_queue_status", "ai_task_queue", ["status"])


def downgrade() -> None:
    for index in (
        "ix_ai_task_queue_status",
        "ix_ai_task_queue_ai_user_id",
        "ix_ai_task_queue_task_id",
    ):
        op.drop_index(index, table_name="ai_task_queue")
    op.drop_table("ai_task_queue")

    for index in (
        "ix_notification_outbox_available_at",
        "ix_notification_outbox_status",
        "ix_notification_outbox_dedup_key",
        "ix_notification_outbox_user_id",
    ):
        op.drop_index(index, table_name="notification_outbox")
    op.drop_table("notification_outbox")

    for index in (
        "ix_task_notifications_created_at",
        "ix_task_notifications_dedup_key",
        "ix_task_notifications_task_id",
        "ix_task_notifications_user_id",
    ):
        op.drop_index(index, table_name="task_notifications")
    op.drop_table("task_notifications")

    for index in ("ix_task_messages_created_at", "ix_task_messages_task_id"):
        op.drop_index(index, table_name="task_messages")
    op.drop_table("task_messages")

    for index in ("ix_task_events_created_at", "ix_task_events_task_id"):
        op.drop_index(index, table_name="task_events")
    op.drop_table("task_events")

    for index in (
        "ix_tasks_created_at",
        "ix_tasks_status",
        "ix_tasks_deadline_at",
        "ix_tasks_assignee_user_id",
        "ix_tasks_creator_user_id",
        "ix_tasks_dataset_id",
        "ix_tasks_project_id",
    ):
        op.drop_index(index, table_name="tasks")
    op.drop_table("tasks")

    for index in (
        "ix_task_drafts_status",
        "ix_task_drafts_project_id",
        "ix_task_drafts_actor_user_id",
    ):
        op.drop_index(index, table_name="task_drafts")
    op.drop_table("task_drafts")