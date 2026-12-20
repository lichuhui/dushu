"""Original articles stay unchanged unless explicitly adopted with a current base hash (Step 10)."""

from __future__ import annotations

import hashlib

import pytest
from sqlalchemy import select

from app.documents import DocumentService
from app.errors import ForbiddenError, NotFoundError, StaleBaseHashError
from app.models import MemoryEntry, TaskAdoption, TaskSnapshot, User
from app.permissions import PermissionService
from app.review import ReviewService
from app.tasks import TaskService
from tests.conftest import make_member


def _owner_id(store):
    with store.session() as db:
        return db.scalar(select(User).where(User.is_owner.is_(True))).id


def test_review_accept_without_adoption_keeps_original_and_revokes_snapshot(
    store, service, owner, project, dataset
):
    owner_id = owner["user"].id
    member = make_member(store, owner_id, "member@dushu.test", "成员甲")["user"]
    service.grant(owner_id, dataset.id, member.id, role_template="read_only")
    text = "年度方案\n- A: 10\n- B: 20\n总计: 100"
    articles = DocumentService(store)
    document = articles.import_document(
        owner_id, dataset.id, filename="年度方案.txt", text=text, title="年度方案"
    )
    tasks = TaskService(store)
    draft = tasks.create_draft(
        owner_id,
        project_id=project.id,
        text="请成员甲审阅《年度方案》\n约束: 不修改原文\n清单:\n- 核对数字",
        idempotency_key="protect-draft",
    )
    assert draft["needs_clarification"] is False
    task = tasks.confirm_draft(
        owner_id, draft["id"], idempotency_key="protect-confirm", explicit_authorized=True
    )["task"]
    snapshot = tasks.prepare_task_input_dataset(task["id"], owner_id)
    original_path = store.data_dir / "documents" / dataset.id
    before_files = sorted(path.name for path in original_path.rglob("*") if path.is_file())
    tasks.perform_action(
        member.id, task["id"], action="start", idempotency_key="protect-start", expected_version=1
    )
    tasks.perform_action(
        member.id,
        task["id"],
        action="submit",
        idempotency_key="protect-submit",
        result_summary="核对完成",
    )
    reviews = ReviewService(store)
    analyzed = reviews.analyze(owner_id, task["id"])
    for finding in analyzed["findings"]:
        if finding["severity"] == "high":
            reviews.decide(
                owner_id, task["id"], finding["id"], decision="accept", note="接受但暂不改稿"
            )

    with pytest.raises(ForbiddenError):
        articles.update_document(
            member.id,
            document.document["id"],
            base_hash=document.version["content_hash"],
            filename="年度方案.txt",
            media_type=document.version["media_type"],
            text="成员直接篡改原文",
        )
    with pytest.raises(StaleBaseHashError):
        articles.update_document(
            owner_id,
            document.document["id"],
            base_hash="0" * 64,
            filename="年度方案.txt",
            media_type=document.version["media_type"],
            text="过期基础哈希覆盖",
        )
    current = articles.get_document(owner_id, document.document["id"])
    assert current["current_version"] == 1
    assert current["current_hash"] == document.version["content_hash"]

    completed = tasks.perform_action(
        owner_id, task["id"], action="review_accept", idempotency_key="protect-accept"
    )
    assert completed["task"]["status"] == "completed"
    assert PermissionService(store).effective_permissions(member.id, snapshot["dataset_id"]) == (
        frozenset()
    )
    with pytest.raises((ForbiddenError, NotFoundError)):
        articles.read_original(member.id, snapshot["article_snapshot_document_id"], 1)
    with store.session() as db:
        snapshot_row = db.scalar(select(TaskSnapshot).where(TaskSnapshot.task_id == task["id"]))
        assert snapshot_row.revoked_at is not None
        assert snapshot_row.purged_at is not None
        assert db.scalars(select(TaskAdoption)).all() == []
        assert db.scalars(select(MemoryEntry)).all() == []
    raw, _ = articles.read_original(owner_id, document.document["id"], 1)
    assert raw == text.encode()
    assert hashlib.sha256(raw).hexdigest() == document.version["content_hash"]
    after_files = sorted(path.name for path in original_path.rglob("*") if path.is_file())
    assert after_files == before_files
    final = articles.get_document(owner_id, document.document["id"])
    assert final["current_version"] == 1
    assert final["current_hash"] == document.version["content_hash"]
