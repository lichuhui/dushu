"""Revocation pauses active AI/human work and prevents unauthorized processing (Step 09)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app import auth
from app.collaboration import MemberService
from app.errors import TaskAuthorizationError
from app.models import AiTaskQueue, AuditEvent, Task
from app.tasks import TaskService
from tests.conftest import make_member


def _create_task(store, owner_id, project_id, assignee_name, key="task"):
    tasks = TaskService(store)
    draft = tasks.create_draft(
        owner_id,
        project_id=project_id,
        text=f"请{assignee_name}整理资料",
        idempotency_key=f"{key}-draft",
    )
    assert draft["needs_clarification"] is False
    confirmed = tasks.confirm_draft(
        owner_id,
        draft["id"],
        idempotency_key=f"{key}-confirm",
        explicit_authorized=True,
    )
    return tasks, confirmed["task"]


def test_grant_revocation_pauses_active_ai_work_and_blocks_worker(
    store, service, owner, project, dataset
):
    owner_id = owner["user"].id
    ai = auth.create_ai_identity(store, actor_user_id=owner_id, display_name="核对助手")
    service.grant(owner_id, dataset.id, ai.id, permissions=["read"])
    tasks, task = _create_task(store, owner_id, project.id, "核对助手", "ai-revoke")
    assert task["snapshot_required"] is False

    claimed = tasks.claim_next_ai_task(owner_id, ai.id)
    assert claimed["task"]["id"] == task["id"]
    assert claimed["task"]["status"] == "in_progress"
    assert claimed["on_behalf_of_user_id"] == owner_id
    with store.session() as db:
        queue = db.scalar(select(AiTaskQueue).where(AiTaskQueue.task_id == task["id"]))
        assert queue.status == "claimed" and queue.on_behalf_of_user_id == owner_id

    progressed = tasks.process_ai_action(
        owner_id,
        ai.id,
        task["id"],
        action="progress",
        idempotency_key="ai-progress-1",
        note="AI_SECRET_BODY_NOT_IN_AUDIT",
    )
    assert progressed["task"]["status"] == "in_progress"

    receipt = service.revoke_with_receipt(owner_id, dataset.id, ai.id)
    assert receipt["revoked"] is True
    assert receipt["active_tasks_paused"] == 1
    assert receipt["status"]["active_tasks"] == "paused"
    current = tasks.get_task(owner_id, task["id"])
    assert current["status"] == "paused"
    assert current["paused_reason"] == "grant_revoked"
    with store.session() as db:
        queue = db.scalar(select(AiTaskQueue).where(AiTaskQueue.task_id == task["id"]))
        assert queue.status == "paused"

    with pytest.raises(TaskAuthorizationError):
        tasks.process_ai_action(
            owner_id,
            ai.id,
            task["id"],
            action="progress",
            idempotency_key="ai-progress-after-revoke",
            note="must not process after revocation",
        )
    assert tasks.get_task(owner_id, task["id"])["status"] == "paused"
    assert tasks.claim_next_ai_task(owner_id, ai.id)["task"] is None

    with store.session() as db:
        audits = db.scalars(select(AuditEvent)).all()
        serialized = " ".join(str(event.detail) for event in audits)
        assert "AI_SECRET_BODY_NOT_IN_AUDIT" not in serialized
        assert "must not process after revocation" not in serialized
        assert any(event.action == "task.paused" for event in audits)


def test_ai_without_grant_is_paused_and_on_behalf_is_restricted(
    store, service, owner, project, dataset
):
    owner_id = owner["user"].id
    ai = auth.create_ai_identity(store, actor_user_id=owner_id, display_name="无授权助手")
    tasks, task = _create_task(store, owner_id, project.id, "无授权助手", "ai-nogrant")
    assert task["snapshot_required"] is True
    member = make_member(store, owner_id, "member@dushu.test", "普通成员")["user"]
    with pytest.raises(TaskAuthorizationError):
        tasks.claim_next_ai_task(member.id, ai.id)
    claimed = tasks.claim_next_ai_task(owner_id, ai.id)
    assert claimed["task"] is None
    current = tasks.get_task(owner_id, task["id"])
    assert current["status"] == "paused"
    assert current["paused_reason"] == "acl_missing"
    with store.session() as db:
        queue = db.scalar(select(AiTaskQueue).where(AiTaskQueue.task_id == task["id"]))
        assert queue.status == "paused"
    assert tasks.claim_next_ai_task(owner_id, ai.id)["task"] is None


def test_member_disablement_pauses_active_task_and_blocks_actions(
    store, service, owner, project, dataset
):
    owner_id = owner["user"].id
    member = make_member(store, owner_id, "member@dushu.test", "成员甲")["user"]
    service.grant(owner_id, dataset.id, member.id, role_template="read_only")
    tasks, task = _create_task(store, owner_id, project.id, "成员甲", "human-disable")
    started = tasks.perform_action(
        member.id, task["id"], action="start", idempotency_key="human-start"
    )
    assert started["task"]["status"] == "in_progress"

    receipt = MemberService(store).disable_member(owner_id, member.id)
    assert receipt["active_tasks_paused"] == 1
    assert receipt["status"]["active_tasks"] == "paused"
    with store.session() as db:
        row = db.get(Task, task["id"])
        assert row.status == "paused"
        assert row.paused_reason == "member_disabled"
    with pytest.raises(TaskAuthorizationError):
        tasks.perform_action(
            member.id,
            task["id"],
            action="progress",
            idempotency_key="human-progress-after-disable",
        )
