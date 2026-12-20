"""Task threads, outbox/inbox deduplication, timers and restart catch-up (Step 09)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from app import auth
from app.models import NotificationOutbox, TaskEvent, TaskMessage, TaskNotification, User
from app.permissions import PermissionService
from app.storage import MetadataStore
from app.tasks import TaskService
from tests.conftest import MEMBER_PASSWORD, OWNER_EMAIL, OWNER_PASSWORD, make_member


def _task_for_member(store, service, owner_id, project_id, dataset_id, now=None):
    member = make_member(store, owner_id, "member@dushu.test", "成员甲")["user"]
    service.grant(owner_id, dataset_id, member.id, role_template="read_only")
    tasks = TaskService(store)
    draft = tasks.create_draft(
        owner_id,
        project_id=project_id,
        text="请成员甲整理资料",
        idempotency_key="draft-msg",
        now=now,
    )
    confirmed = tasks.confirm_draft(
        owner_id,
        draft["id"],
        idempotency_key="confirm-msg",
        explicit_authorized=True,
        now=now,
    )
    return tasks, member, confirmed["task"]


def test_messages_trigger_deduplicated_notifications_and_resolve_commands(
    store, service, owner, project, dataset
):
    tasks, member, task = _task_for_member(store, service, owner["user"].id, project.id, dataset.id)
    sent = tasks.post_message(
        member.id,
        task["id"],
        content="需要补充原始数据",
        idempotency_key="msg-1",
    )
    repeated = tasks.post_message(
        member.id,
        task["id"],
        content="需要补充原始数据",
        idempotency_key="msg-1",
    )
    assert sent["message"]["id"] == repeated["message"]["id"]
    assert repeated["idempotent_replay"] is True
    with store.session() as db:
        assert len(db.scalars(select(TaskMessage)).all()) == 1
        message_outbox = [
            row
            for row in db.scalars(select(NotificationOutbox)).all()
            if row.kind == "task_message"
        ]
        assert len(message_outbox) == 1
    owner_notes = tasks.list_notifications(owner["user"].id)
    assert len(owner_notes) == 1
    assert owner_notes[0]["kind"] == "task_message"
    assert [n for n in tasks.list_notifications(member.id) if n["kind"] == "task_message"] == []

    reply = tasks.post_message(
        owner["user"].id,
        task["id"],
        content="已补充",
        idempotency_key="msg-2",
    )
    assert reply["idempotent_replay"] is False
    message_notes = [n for n in tasks.list_notifications(member.id) if n["kind"] == "task_message"]
    assert len(message_notes) == 1
    read = tasks.mark_notification_read(member.id, message_notes[0]["id"])
    assert read["read_at"] is not None
    unread = tasks.list_notifications(member.id, unread_only=True)
    assert all(n["kind"] != "task_message" for n in unread)
    replay_read = tasks.mark_notification_read(member.id, message_notes[0]["id"])
    assert replay_read["read_at"] == read["read_at"]

    # progress? resolves read-only; remind and send result target the selected task only.
    progress = tasks.resolve_command(
        owner["user"].id,
        task["id"],
        command="progress?",
        idempotency_key="cmd-progress",
    )
    assert progress["resolved_action"] == "read"
    assert progress["created_event"] is False
    assert progress["task"]["id"] == task["id"]

    reminded = tasks.resolve_command(
        owner["user"].id,
        task["id"],
        command="remind",
        idempotency_key="cmd-remind-1",
    )
    assert reminded["resolved_action"] == "remind"
    assert reminded["task"]["status"] == "queued"
    reminded_again = tasks.resolve_command(
        owner["user"].id,
        task["id"],
        command="remind",
        idempotency_key="cmd-remind-1",
    )
    assert reminded_again["idempotent_replay"] is True
    assert reminded_again["event_id"] == reminded["event_id"]
    reminder_notes = [
        n for n in tasks.list_notifications(member.id) if n["kind"] == "task_reminder"
    ]
    assert len(reminder_notes) == 1

    tasks.perform_action(member.id, task["id"], action="start", idempotency_key="cmd-start")
    sent_result = tasks.resolve_command(
        member.id,
        task["id"],
        command="send result",
        idempotency_key="cmd-send-1",
        result_summary="完成整理",
    )
    assert sent_result["resolved_action"] == "submit"
    assert sent_result["task"]["status"] == "pending_review"
    duplicate_result = tasks.resolve_command(
        member.id,
        task["id"],
        command="send result",
        idempotency_key="cmd-send-2",
        result_summary="再次发送不应重复提交",
    )
    assert duplicate_result["already_submitted"] is True
    assert duplicate_result["created_event"] is False
    with store.session() as db:
        submissions = [
            event for event in db.scalars(select(TaskEvent)).all() if event.action == "submit"
        ]
        assert len(submissions) == 1


def test_timers_reminders_and_outbox_replay_are_deduplicated_across_restart(tmp_path):
    data_dir = tmp_path / "task-restart-data"
    store = MetadataStore(data_dir=data_dir)
    try:
        owner = auth.bootstrap_owner(
            store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者"
        )
        service = PermissionService(store)
        project = service.create_project(owner.id, "计时项目")
        dataset = service.create_dataset(owner.id, project_id=project.id, display_name="项目资料")
        member = auth.create_member(
            store,
            actor_user_id=owner.id,
            email="member@dushu.test",
            password=MEMBER_PASSWORD,
            display_name="成员甲",
        )
        service.grant(owner.id, dataset.id, member.id, role_template="read_only")
        tasks = TaskService(store)
        parse_time = datetime(2026, 12, 19, 9, 0, 0)
        draft = tasks.create_draft(
            owner.id,
            project_id=project.id,
            text="请成员甲整理资料, 明天完成",
            idempotency_key="timer-draft",
            now=parse_time,
        )
        confirmed = tasks.confirm_draft(
            owner.id,
            draft["id"],
            idempotency_key="timer-confirm",
            explicit_authorized=True,
            now=parse_time,
        )
        assert confirmed["task"]["deadline_at"] == "2026-12-20T23:59:59"

        before_due = tasks.scan_timers(datetime(2026, 12, 20, 1, 0, 0))
        assert before_due["enqueued"] >= 1
        again = tasks.scan_timers(datetime(2026, 12, 20, 2, 0, 0))
        assert again["enqueued"] == 0
        with store.session() as db:
            kinds = [n.kind for n in db.scalars(select(TaskNotification)).all()]
            assert kinds.count("task_deadline24h") == 1
    finally:
        store.close()

    # Restart/sleep catch-up: overdue reminder is emitted once after reopen.
    reopened = MetadataStore(data_dir=data_dir)
    try:
        tasks = TaskService(reopened)
        overdue = tasks.scan_timers(datetime(2026, 12, 21, 1, 0, 0))
        assert overdue["enqueued"] == 1
        assert tasks.scan_timers(datetime(2026, 12, 21, 2, 0, 0))["enqueued"] == 0
        with reopened.session() as db:
            member = db.scalar(select(User).where(User.email == "member@dushu.test"))
            notifications = db.scalars(
                select(TaskNotification).where(TaskNotification.user_id == member.id)
            ).all()
            assert [n.kind for n in notifications].count("task_overdue") == 1
            assert [n.kind for n in notifications].count("task_deadline24h") == 1
    finally:
        reopened.close()

    # Returned-task reminder also fires once per returned event and survives replay.
    again_store = MetadataStore(data_dir=data_dir)
    try:
        tasks = TaskService(again_store)
        with again_store.session() as db:
            owner = db.scalar(select(User).where(User.email == OWNER_EMAIL))
            member = db.scalar(select(User).where(User.email == "member@dushu.test"))
        project = PermissionService(again_store).list_authorized_datasets(owner.id)[0]
        project_id = project.project_id
        draft = tasks.create_draft(
            owner.id,
            project_id=project_id,
            text="请成员甲整理资料",
            idempotency_key="returned-draft",
        )
        task = tasks.confirm_draft(
            owner.id,
            draft["id"],
            idempotency_key="returned-confirm",
            explicit_authorized=True,
        )["task"]
        tasks.perform_action(member.id, task["id"], action="start", idempotency_key="ret-start")
        tasks.perform_action(
            member.id,
            task["id"],
            action="submit",
            idempotency_key="ret-submit",
            result_summary="初稿",
        )
        returned = tasks.perform_action(
            owner.id,
            task["id"],
            action="review_return",
            idempotency_key="ret-return",
            note="补充来源",
        )
        assert returned["task"]["status"] == "returned"
        scan_time = datetime(2026, 12, 22, 1, 0, 0)
        assert tasks.scan_timers(scan_time)["enqueued"] == 1
        assert tasks.scan_timers(scan_time)["enqueued"] == 0
        with again_store.session() as db:
            reminders = db.scalars(
                select(TaskNotification).where(
                    TaskNotification.task_id == task["id"],
                    TaskNotification.kind == "task_returned_reminder",
                )
            ).all()
            assert len(reminders) == 1
    finally:
        again_store.close()

    replay_store = MetadataStore(data_dir=data_dir)
    try:
        scan = TaskService(replay_store).scan_timers(datetime(2026, 12, 22, 2, 0, 0))
        assert scan["enqueued"] == 0
        with replay_store.session() as db:
            returned_reminders = db.scalars(
                select(TaskNotification).where(TaskNotification.kind == "task_returned_reminder")
            ).all()
            assert len(returned_reminders) == 1
    finally:
        replay_store.close()
