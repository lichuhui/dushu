"""Owner-assigned tasks, readable task scope names and snapshot ACL for implicit owners."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app import auth
from app.documents import DocumentService
from app.errors import DraftAmbiguousError
from app.models import Task
from app.review import ReviewService
from app.tasks import TaskService
from tests.conftest import MEMBER_PASSWORD, make_member


def _member_with_read(
    store, service, owner_id, dataset_id, email="member@dushu.test", name="成员甲"
):
    member = make_member(store, owner_id, email, name)
    service.grant(owner_id, dataset_id, member["user"].id, role_template="read_only")
    return member["user"]


def test_self_assigned_draft_asks_for_another_assignee_and_blocks_confirm(
    store, service, owner, project, dataset
):
    owner_id = owner["user"].id
    member = _member_with_read(store, service, owner_id, dataset.id)
    tasks = TaskService(store)
    draft = tasks.create_draft(
        owner_id,
        project_id=project.id,
        text="请所有者整理资料\n清单:\n- 提取要点",
        idempotency_key="self-assignee-draft",
    )
    assert draft["needs_clarification"] is True
    assert draft["requires_confirmation"] is False
    ambiguity = draft["ambiguities"][0]
    assert ambiguity["field"] == "assignee"
    assert ambiguity["reason"] == "self_assignee"
    assert "不能把任务分派给自己" in ambiguity["question"]
    assert draft["parsed"]["assignee_user_id"] is None
    assert [item["id"] for item in ambiguity["candidates"]] == [member.id]

    with pytest.raises(DraftAmbiguousError):
        tasks.confirm_draft(
            owner_id,
            draft["id"],
            idempotency_key="confirm-self-assignee",
            explicit_authorized=True,
        )
    with store.session() as db:
        assert db.scalars(select(Task)).all() == []


def test_task_payload_exposes_readable_scope_names(store, service, owner, project, dataset):
    owner_id = owner["user"].id
    _member_with_read(store, service, owner_id, dataset.id)
    tasks = TaskService(store)
    draft = tasks.create_draft(
        owner_id,
        project_id=project.id,
        text="请成员甲整理资料\n清单:\n- 提取要点",
        idempotency_key="readable-scope-draft",
    )
    assert draft["needs_clarification"] is False
    confirmed = tasks.confirm_draft(
        owner_id,
        draft["id"],
        idempotency_key="confirm-readable-scope",
        explicit_authorized=True,
    )
    task = confirmed["task"]
    assert task["dataset_name"] == dataset.display_name
    assert task["project_name"] == project.name
    listed = tasks.list_tasks(owner_id)[0]
    assert listed["dataset_name"] == dataset.display_name
    assert listed["project_name"] == project.name


def test_owner_assignee_snapshot_does_not_attempt_owner_acl_grant(
    store, service, owner, project, dataset
):
    owner_id = owner["user"].id
    article = DocumentService(store).import_document(
        owner_id,
        dataset.id,
        filename="年度方案.txt",
        text="年度方案正文",
        title="年度方案",
    )
    with store.session() as db:
        task = Task(
            project_id=project.id,
            dataset_id=dataset.id,
            creator_user_id=owner_id,
            assignee_user_id=owner_id,
            title="自己整理资料",
            article_document_id=article.document["id"],
            snapshot_required=True,
            status="processing",
            version=1,
        )
        db.add(task)
        db.flush()
        task_id = task.id

    tasks = TaskService(store)
    snapshot = tasks.prepare_task_input_dataset(task_id, owner_id)
    assert snapshot["dataset_id"] != dataset.id
    # Owners already have implicit read access to the private snapshot, so no explicit ACL
    # row is created and the grant path never tries to change owner access (which is 403).
    assert snapshot["acl"]["grant_id"] is None
    assert snapshot["acl"]["active"] is False
    assert snapshot["acl"]["permissions"] == []
    assert "read" in service.effective_permissions(owner_id, snapshot["dataset_id"])

    replay = tasks.prepare_task_input_dataset(task_id, owner_id)
    assert replay["id"] == snapshot["id"]
    assert replay["idempotent_replay"] is True


def test_snapshot_grant_and_close_do_not_sign_assignee_out(
    store, service, owner, project, dataset
):
    owner_id = owner["user"].id
    member = make_member(store, owner_id, "session@dushu.test", "成员甲")
    service.grant(owner_id, dataset.id, member["user"].id, role_template="read_only")
    # A grant on a shared dataset bumps the permission epoch; log in afterwards.
    member_token = auth.authenticate(
        store, email="session@dushu.test", password=MEMBER_PASSWORD
    )
    DocumentService(store).import_document(
        owner_id,
        dataset.id,
        filename="年度方案.txt",
        text="年度方案正文",
        title="年度方案",
    )
    tasks = TaskService(store)
    draft = tasks.create_draft(
        owner_id,
        project_id=project.id,
        text="请成员甲审阅《年度方案》\n约束: 只指出问题\n清单:\n- 核对数字",
        idempotency_key="session-draft",
    )
    assert draft["needs_clarification"] is False
    task = tasks.confirm_draft(
        owner_id, draft["id"], idempotency_key="session-confirm", explicit_authorized=True
    )["task"]
    snapshot = tasks.prepare_task_input_dataset(task["id"], owner_id)
    assert snapshot["acl"]["active"] is True
    # Preparing the task snapshot is task-scoped and must not log the assignee out.
    assert auth.resolve_session(store, member_token.token).user.id == member["user"].id
    tasks.perform_action(
        member["user"].id,
        task["id"],
        action="start",
        idempotency_key="session-start",
        expected_version=task["version"],
    )
    tasks.perform_action(
        member["user"].id,
        task["id"],
        action="submit",
        idempotency_key="session-submit",
        result_summary="已完成整理",
    )
    ReviewService(store).analyze(owner_id, task["id"])
    tasks.perform_action(
        owner_id, task["id"], action="review_accept", idempotency_key="session-accept"
    )
    # Closing the task revokes snapshot access without signing the assignee out either.
    assert auth.resolve_session(store, member_token.token).user.id == member["user"].id
    assert service.effective_permissions(member["user"].id, snapshot["dataset_id"]) == frozenset()
    assert "read" in service.effective_permissions(member["user"].id, dataset.id)
