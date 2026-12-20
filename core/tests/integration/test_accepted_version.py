"""Explicit accepted-finding adoption, base-hash checks and version provenance (Step 10)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.documents import DocumentService
from app.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    StaleBaseHashError,
    TaskAuthorizationError,
    ValidationError,
)
from app.models import MemoryEntry, TaskAdoption, TaskSnapshot, User
from app.permissions import PermissionService
from app.review import ReviewService
from app.tasks import TaskService
from tests.conftest import make_member


def _owner_id(store):
    with store.session() as db:
        return db.scalar(select(User).where(User.is_owner.is_(True))).id


def _review_task(store, tasks, project, owner_id, member_id, title, key):
    draft = tasks.create_draft(
        owner_id,
        project_id=project.id,
        text=f"请成员甲审阅《{title}》\n约束: 不修改原文\n清单:\n- 核对数字\n结果放到 项目资料",
        idempotency_key=key,
    )
    assert draft["needs_clarification"] is False
    task = tasks.confirm_draft(
        owner_id, draft["id"], idempotency_key=f"confirm-{key}", explicit_authorized=True
    )["task"]
    snapshot = tasks.prepare_task_input_dataset(task["id"], owner_id)
    tasks.perform_action(
        member_id, task["id"], action="start", idempotency_key=f"start-{key}", expected_version=1
    )
    tasks.perform_action(
        member_id,
        task["id"],
        action="submit",
        idempotency_key=f"submit-{key}",
        result_summary="已完成核对",
    )
    return task, snapshot


def _accept_all_high(store, owner_id, task_id):
    reviews = ReviewService(store)
    analyzed = reviews.analyze(owner_id, task_id)
    assert analyzed["findings"]
    accepted = []
    for finding in analyzed["findings"]:
        if finding["severity"] == "high":
            decision = reviews.decide(
                owner_id, task_id, finding["id"], decision="accept", note="采纳"
            )
            accepted.append(decision["finding"]["id"])
    return accepted


def test_adoption_rejects_stale_base_and_creates_version_with_provenance(
    store, service, owner, project, dataset
):
    owner_id = owner["user"].id
    member = make_member(store, owner_id, "member@dushu.test", "成员甲")["user"]
    service.grant(owner_id, dataset.id, member.id, role_template="read_only")
    articles = DocumentService(store)
    tasks = TaskService(store)
    reviews = ReviewService(store)

    first = articles.import_document(
        owner_id,
        dataset.id,
        filename="年度方案.txt",
        text="年度方案\n- 人工: 60\n- 运营: 50\n总计: 100",
        title="年度方案",
    )
    task1, snap1 = _review_task(
        store, tasks, project, owner_id, member.id, "年度方案", "adopt-stale"
    )
    accepted1 = _accept_all_high(store, owner_id, task1["id"])
    assert accepted1
    with pytest.raises(TaskAuthorizationError):
        reviews.adopt_accepted(
            member.id,
            task1["id"],
            base_hash=snap1["article_content_hash"],
            new_text="不应被允许",
        )
    external = articles.update_document(
        owner_id,
        first.document["id"],
        base_hash=first.version["content_hash"],
        filename="年度方案.txt",
        media_type=first.version["media_type"],
        text="年度方案\n外部编辑后的版本\n总计: 120",
        title="年度方案",
    )
    assert external.version["version"] == 2
    with pytest.raises(StaleBaseHashError):
        reviews.adopt_accepted(
            owner_id,
            task1["id"],
            base_hash=snap1["article_content_hash"],
            new_text="旧快照改写",
        )
    with pytest.raises(StaleBaseHashError):
        reviews.adopt_accepted(
            owner_id,
            task1["id"],
            base_hash=external.version["content_hash"],
            new_text="绕过快照改写",
        )
    with store.session() as db:
        assert db.scalar(select(TaskAdoption).where(TaskAdoption.task_id == task1["id"])) is None
        assert db.scalars(select(MemoryEntry)).all() == []
    current = articles.get_document(owner_id, first.document["id"])
    assert current["current_version"] == 2
    assert current["current_hash"] == external.version["content_hash"]

    second = articles.import_document(
        owner_id,
        dataset.id,
        filename="第二方案.txt",
        text="第二方案\n- 研发: 10\n- 市场: 20\n总计: 100",
        title="第二方案",
    )
    task2, snap2 = _review_task(store, tasks, project, owner_id, member.id, "第二方案", "adopt-ok")
    accepted2 = _accept_all_high(store, owner_id, task2["id"])
    new_text = "第二方案\n- 研发: 10\n- 市场: 20\n总计: 30\n已按审阅意见修正"
    adopted = reviews.adopt_accepted(
        owner_id,
        task2["id"],
        base_hash=snap2["article_content_hash"],
        new_text=new_text,
        note="采纳修正",
    )
    assert adopted["version"]["version"] == 2
    assert adopted["adoption"]["new_version_number"] == 2
    assert adopted["adoption"]["new_version_id"] == adopted["version"]["id"]
    assert adopted["adoption"]["base_hash"] == snap2["article_content_hash"]
    assert adopted["adoption"]["accepted_finding_ids"] == accepted2
    assert adopted["adoption"]["assignee_user_id"] == member.id
    assert adopted["adoption"]["actor_user_id"] == owner_id
    assert adopted["document"]["current_version"] == 2
    assert adopted["original_version_preserved"] is True
    with store.session() as db:
        memories = db.scalars(select(MemoryEntry)).all()
        assert len(memories) == 1
        assert memories[0].origin == "task_review_adoption"
        assert memories[0].source_document_id == second.document["id"]
        assert memories[0].source_version == 2
        assert memories[0].dataset_id == dataset.id
        assert memories[0].confirmed_by == owner_id
        assert "accepted task review" in memories[0].text

    old_raw, _ = articles.read_original(owner_id, second.document["id"], 1)
    new_raw, _ = articles.read_original(owner_id, second.document["id"], 2)
    assert old_raw == "第二方案\n- 研发: 10\n- 市场: 20\n总计: 100".encode()
    assert new_raw == new_text.encode()
    with pytest.raises(ConflictError):
        reviews.adopt_accepted(
            owner_id,
            task2["id"],
            base_hash=snap2["article_content_hash"],
            new_text="再次采纳",
        )

    completed = tasks.perform_action(
        owner_id, task2["id"], action="review_accept", idempotency_key="accept-adopted"
    )
    assert completed["task"]["status"] == "completed"
    assert PermissionService(store).effective_permissions(member.id, snap2["dataset_id"]) == (
        frozenset()
    )
    with pytest.raises((ForbiddenError, NotFoundError)):
        articles.read_original(member.id, snap2["article_snapshot_document_id"], 1)
    with store.session() as db:
        snapshot_row = db.scalar(select(TaskSnapshot).where(TaskSnapshot.task_id == task2["id"]))
        assert snapshot_row.revoked_at is not None
        assert snapshot_row.purged_at is not None
        adoption_row = db.scalar(select(TaskAdoption).where(TaskAdoption.task_id == task2["id"]))
        assert adoption_row is not None
    final_doc = articles.get_document(owner_id, second.document["id"])
    assert final_doc["current_version"] == 2
    assert articles.read_original(owner_id, second.document["id"], 1)[0] == old_raw

    no_accept_doc = articles.import_document(
        owner_id,
        dataset.id,
        filename="第三方案.txt",
        text="第三方案\n- A: 1\n- B: 1\n总计: 9",
        title="第三方案",
    )
    task3, snap3 = _review_task(
        store, tasks, project, owner_id, member.id, "第三方案", "adopt-none"
    )
    third_review = reviews.analyze(owner_id, task3["id"])
    for finding in third_review["findings"]:
        if finding["severity"] == "high":
            reviews.decide(owner_id, task3["id"], finding["id"], decision="reject", note="不采纳")
    with pytest.raises(ValidationError):
        reviews.adopt_accepted(
            owner_id,
            task3["id"],
            base_hash=snap3["article_content_hash"],
            new_text="无采纳发现时的改写",
        )
    assert articles.get_document(owner_id, no_accept_doc.document["id"])["current_version"] == 1
