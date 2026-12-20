"""Durable task drafts, idempotency, version checks and review boundary (Step 09)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.errors import (
    DraftAmbiguousError,
    DuplicateTaskEventError,
    StaleTaskVersionError,
    TaskAuthorizationError,
    TaskStateError,
    TaskTerminalError,
    ValidationError,
)
from app.models import Task, TaskDraft, TaskEvent
from app.runtime import LaunchConfig
from app.tasks import TaskService
from tests.conftest import MEMBER_PASSWORD, OWNER_PASSWORD, make_member


def _member_with_read(
    store, service, owner_id, dataset_id, email="member@dushu.test", name="成员甲"
):
    member = make_member(store, owner_id, email, name)
    service.grant(owner_id, dataset_id, member["user"].id, role_template="read_only")
    return member["user"]


def _ready_draft(service, owner_id, project_id, member_name, key="draft-1"):
    return service.create_draft(
        owner_id,
        project_id=project_id,
        text=f"请{member_name}整理资料\n清单:\n- 提取要点",
        idempotency_key=key,
    )


def test_confirm_and_actions_are_idempotent_versioned_and_terminal_safe(
    store, service, owner, project, dataset
):
    member = _member_with_read(store, service, owner["user"].id, dataset.id)
    tasks = TaskService(store)
    draft = _ready_draft(tasks, owner["user"].id, project.id, "成员甲")
    assert draft["needs_clarification"] is False
    assert draft["task_created"] is False
    assert draft["parsed"]["dataset_id"] == dataset.id
    assert draft["parsed"]["assignee_user_id"] == member.id

    replay_draft = _ready_draft(tasks, owner["user"].id, project.id, "成员甲")
    assert replay_draft["id"] == draft["id"]
    assert replay_draft["idempotent_replay"] is True

    with pytest.raises(TaskAuthorizationError):
        tasks.confirm_draft(
            owner["user"].id,
            draft["id"],
            idempotency_key="confirm-no-auth",
            explicit_authorized=False,
        )
    with store.session() as db:
        assert db.scalars(select(Task)).all() == []

    confirmed = tasks.confirm_draft(
        owner["user"].id,
        draft["id"],
        idempotency_key="confirm-1",
        explicit_authorized=True,
    )
    task = confirmed["task"]
    assert task["status"] == "queued"
    assert task["version"] == 1
    assert confirmed["snapshot_deferred_to_step10"] is False
    assert confirmed["idempotent_replay"] is False

    replayed = tasks.confirm_draft(
        owner["user"].id,
        draft["id"],
        idempotency_key="confirm-1",
        explicit_authorized=True,
    )
    assert replayed["idempotent_replay"] is True
    assert replayed["task"]["id"] == task["id"]
    again_new_key = tasks.confirm_draft(
        owner["user"].id,
        draft["id"],
        idempotency_key="confirm-2",
        explicit_authorized=True,
    )
    assert again_new_key["task"]["id"] == task["id"]
    assert again_new_key["idempotent_replay"] is True
    with store.session() as db:
        assert len(db.scalars(select(Task)).all()) == 1
        assert len(db.scalars(select(TaskEvent)).all()) == 1
        assert db.get(TaskDraft, draft["id"]).status == "confirmed"

    started = tasks.perform_action(
        member.id,
        task["id"],
        action="start",
        idempotency_key="start-1",
        expected_version=1,
    )
    assert started["task"]["status"] == "in_progress"
    assert started["task"]["version"] == 2
    start_replay = tasks.perform_action(
        member.id,
        task["id"],
        action="start",
        idempotency_key="start-1",
        expected_version=1,
    )
    assert start_replay["idempotent_replay"] is True
    assert start_replay["event_id"] == started["event_id"]
    assert start_replay["task"]["version"] == 2

    with pytest.raises(DuplicateTaskEventError):
        tasks.perform_action(
            member.id,
            task["id"],
            action="progress",
            idempotency_key="start-1",
        )
    with pytest.raises(StaleTaskVersionError):
        tasks.perform_action(
            member.id,
            task["id"],
            action="progress",
            idempotency_key="progress-stale",
            expected_version=1,
        )

    progressed = tasks.perform_action(
        member.id,
        task["id"],
        action="progress",
        idempotency_key="progress-1",
        expected_version=2,
        checklist=[{"id": "item-1", "text": "提取要点", "done": True}],
        note="已完成第一项",
    )
    assert progressed["task"]["version"] == 3
    assert progressed["task"]["checklist"][0]["done"] is True
    with store.session() as db:
        assert len(db.scalars(select(TaskEvent)).all()) == 3

    # Submission only moves to pending_review; never straight to completed.
    submitted = tasks.perform_action(
        member.id,
        task["id"],
        action="submit",
        idempotency_key="submit-1",
        result_summary="整理完成, 附三条结论",
    )
    assert submitted["task"]["status"] == "pending_review"
    assert submitted["task"]["reviewed_by"] is None

    with pytest.raises(TaskAuthorizationError):
        tasks.perform_action(
            member.id,
            task["id"],
            action="review_accept",
            idempotency_key="self-review",
        )
    with pytest.raises(TaskAuthorizationError):
        tasks.perform_action(
            owner["user"].id,
            task["id"],
            action="submit",
            idempotency_key="owner-submit",
            result_summary="owner cannot submit for assignee",
        )

    accepted = tasks.perform_action(
        owner["user"].id,
        task["id"],
        action="review_accept",
        idempotency_key="accept-1",
        note="已核对",
    )
    assert accepted["task"]["status"] == "completed"
    assert accepted["task"]["review_decision"] == "accepted"
    assert accepted["task"]["reviewed_by"] == owner["user"].id
    assert accepted["task"]["completed_at"] is not None

    for action in ("start", "cancel", "review_return"):
        with pytest.raises(TaskTerminalError):
            tasks.perform_action(
                owner["user"].id,
                task["id"],
                action=action,
                idempotency_key=f"reopen-{action}",
            )


def test_ambiguous_draft_asks_and_creates_no_task(store, service, owner, project, dataset):
    make_member(store, owner["user"].id, "same1@dushu.test", "重复成员")
    make_member(store, owner["user"].id, "same2@dushu.test", "重复成员")
    service.grant(
        owner["user"].id,
        dataset.id,
        make_member(store, owner["user"].id, "reader@dushu.test", "读者")["user"].id,
        role_template="read_only",
    )
    tasks = TaskService(store)
    draft = tasks.create_draft(
        owner["user"].id,
        project_id=project.id,
        text="请重复成员整理资料",
        idempotency_key="ambiguous-1",
    )
    assert draft["needs_clarification"] is True
    fields = {item["field"]: item for item in draft["ambiguities"]}
    assert fields["assignee"]["reason"] == "same_name_members"
    with pytest.raises(DraftAmbiguousError):
        tasks.confirm_draft(
            owner["user"].id,
            draft["id"],
            idempotency_key="ambiguous-confirm",
            explicit_authorized=True,
        )
    with store.session() as db:
        assert db.scalars(select(Task)).all() == []
    assert tasks.discard_draft(owner["user"].id, draft["id"])["status"] == "discarded"
    with pytest.raises(TaskStateError):
        tasks.confirm_draft(
            owner["user"].id,
            draft["id"],
            idempotency_key="discarded-confirm",
            explicit_authorized=True,
        )


def test_submitter_cannot_self_accept_and_review_return_requires_note(
    store, service, owner, project, dataset
):
    member = _member_with_read(store, service, owner["user"].id, dataset.id)
    tasks = TaskService(store)
    draft = _ready_draft(tasks, owner["user"].id, project.id, "成员甲", "draft-review")
    task = tasks.confirm_draft(
        owner["user"].id,
        draft["id"],
        idempotency_key="confirm-review",
        explicit_authorized=True,
    )["task"]
    tasks.perform_action(member.id, task["id"], action="start", idempotency_key="r-start")
    tasks.perform_action(
        member.id,
        task["id"],
        action="submit",
        idempotency_key="r-submit",
        result_summary="初稿",
    )
    with pytest.raises(ValidationError):
        tasks.perform_action(
            owner["user"].id,
            task["id"],
            action="review_return",
            idempotency_key="return-no-note",
        )
    returned = tasks.perform_action(
        owner["user"].id,
        task["id"],
        action="review_return",
        idempotency_key="return-1",
        note="补充来源",
    )
    assert returned["task"]["status"] == "returned"
    assert returned["task"]["review_decision"] == "returned"
    resumed = tasks.perform_action(
        member.id,
        task["id"],
        action="resume",
        idempotency_key="resume-1",
    )
    assert resumed["task"]["status"] == "in_progress"


def test_task_delegation_api_vertical_slice(tmp_path):
    launch_token = "task-api-launch-token-2026"
    data_dir = tmp_path / "task-api-data"
    data_dir.mkdir()
    app = __import__("app.main", fromlist=["create_app"]).create_app(
        LaunchConfig(token=launch_token, data_dir=data_dir)
    )
    headers = {"Authorization": f"Bearer {launch_token}"}
    with TestClient(app) as client:
        assert (
            client.post(
                "/onboarding/initialize",
                headers=headers,
                json={
                    "owner_email": "owner@dushu.test",
                    "owner_password": OWNER_PASSWORD,
                    "display_name": "所有者",
                },
            ).status_code
            == 200
        )
        owner_session = client.post(
            "/account/login",
            headers=headers,
            json={"email": "owner@dushu.test", "password": OWNER_PASSWORD},
        ).json()["session_token"]
        project = client.post(
            "/projects",
            headers=headers,
            json={"session_token": owner_session, "name": "委派项目"},
        ).json()
        dataset = client.post(
            f"/projects/{project['id']}/datasets",
            headers=headers,
            json={"session_token": owner_session, "display_name": "项目资料"},
        ).json()
        created_member = client.post(
            "/account/members",
            headers=headers,
            json={
                "session_token": owner_session,
                "email": "member@dushu.test",
                "password": MEMBER_PASSWORD,
                "display_name": "成员甲",
            },
        )
        assert created_member.status_code == 200
        member_id = created_member.json()["id"]
        grant = client.post(
            f"/datasets/{dataset['id']}/grants",
            headers=headers,
            json={
                "session_token": owner_session,
                "target_user_id": member_id,
                "role_template": "read_only",
            },
        )
        assert grant.status_code == 200
        draft = client.post(
            "/tasks/drafts",
            headers=headers,
            json={
                "session_token": owner_session,
                "project_id": project["id"],
                "text": "请成员甲整理资料\n- 提取要点",
                "idempotency_key": "api-draft-1",
            },
        )
        assert draft.status_code == 200
        draft_body = draft.json()
        assert draft_body["needs_clarification"] is False
        confirm = client.post(
            f"/tasks/drafts/{draft_body['id']}/confirm",
            headers=headers,
            json={
                "session_token": owner_session,
                "idempotency_key": "api-confirm-1",
                "explicit_authorized": True,
            },
        )
        assert confirm.status_code == 200
        task = confirm.json()["task"]
        assert task["status"] == "queued" and task["assignee_user_id"] == member_id

        member_session = client.post(
            "/account/login",
            headers=headers,
            json={"email": "member@dushu.test", "password": MEMBER_PASSWORD},
        ).json()["session_token"]
        inbox = client.get(
            "/tasks?scope=inbox", headers={**headers, "X-Dushu-Session": member_session}
        )
        assert inbox.status_code == 200
        assert [row["id"] for row in inbox.json()["tasks"]] == [task["id"]]
        start = client.post(
            f"/tasks/{task['id']}/actions",
            headers=headers,
            json={
                "session_token": member_session,
                "action": "start",
                "idempotency_key": "api-start-1",
                "expected_version": 1,
            },
        )
        assert start.status_code == 200
        assert start.json()["task"]["status"] == "in_progress"
        message = client.post(
            f"/tasks/{task['id']}/messages",
            headers=headers,
            json={
                "session_token": member_session,
                "content": "已开始整理",
                "idempotency_key": "api-msg-1",
            },
        )
        assert message.status_code == 200
        requested = client.post(
            f"/tasks/{task['id']}/actions",
            headers=headers,
            json={
                "session_token": member_session,
                "action": "request_material",
                "idempotency_key": "api-request-1",
                "note": "请补充最新预算表",
            },
        )
        assert requested.status_code == 200
        assert requested.json()["task"]["status"] == "waiting_material"
        supplemented = client.post(
            f"/tasks/{task['id']}/actions",
            headers=headers,
            json={
                "session_token": owner_session,
                "action": "supplement",
                "idempotency_key": "api-supplement-1",
                "note": "已补充 2026-12 预算表",
            },
        )
        assert supplemented.status_code == 200
        assert supplemented.json()["task"]["status"] == "in_progress"
        sent = client.post(
            "/tasks/resolve-command",
            headers=headers,
            json={
                "session_token": member_session,
                "task_id": task["id"],
                "command": "send result",
                "idempotency_key": "api-send-1",
                "result_summary": "完成整理",
            },
        )
        assert sent.status_code == 200
        assert sent.json()["task"]["status"] == "pending_review"
        notifications = client.get(
            "/notifications", headers={**headers, "X-Dushu-Session": owner_session}
        )
        assert notifications.status_code == 200
        kinds = {row["kind"] for row in notifications.json()["notifications"]}
        assert {"task_message", "task_submitted"} <= kinds
        review = client.post(
            f"/tasks/{task['id']}/actions",
            headers=headers,
            json={
                "session_token": owner_session,
                "action": "review_accept",
                "idempotency_key": "api-accept-1",
                "note": "通过",
            },
        )
        assert review.status_code == 200
        assert review.json()["task"]["status"] == "completed"
        reopen = client.post(
            f"/tasks/{task['id']}/actions",
            headers=headers,
            json={
                "session_token": owner_session,
                "action": "cancel",
                "idempotency_key": "api-cancel-terminal",
            },
        )
        assert reopen.status_code == 409
        assert reopen.json()["error"]["code"] == "task_terminal"
