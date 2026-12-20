"""Per-task immutable snapshots and isolated snapshot ACL (Step 10)."""

from __future__ import annotations

import hashlib

import pytest
from sqlalchemy import select

from app import auth
from app.documents import DocumentService
from app.errors import ForbiddenError
from app.models import AclGrant, TaskSnapshot, User
from app.permissions import PermissionService
from app.review import ReviewService, SnapshotService
from app.tasks import TaskService
from tests.conftest import make_member


def _confirm_review_task(store, tasks, project, dataset_id, text, key):
    draft = tasks.create_draft(
        _owner_id(store), project_id=project.id, text=text, idempotency_key=key
    )
    assert draft["needs_clarification"] is False
    confirmed = tasks.confirm_draft(
        _owner_id(store),
        draft["id"],
        idempotency_key=f"confirm-{key}",
        explicit_authorized=True,
    )
    return confirmed["task"]


def _owner_id(store):
    with store.session() as db:
        return db.scalar(select(User).where(User.is_owner.is_(True))).id


def test_human_snapshot_has_one_read_grant_and_explicit_reference_only(
    store, service, owner, project, dataset
):
    owner_id = owner["user"].id
    member = make_member(store, owner_id, "member@dushu.test", "成员甲")["user"]
    service.grant(owner_id, dataset.id, member.id, role_template="read_only")
    articles = DocumentService(store)
    article = articles.import_document(
        owner_id,
        dataset.id,
        filename="年度方案.txt",
        text="年度方案\n- 人工: 60\n- 运营: 50\n总计: 100",
        title="年度方案",
    )
    reference = articles.import_document(
        owner_id,
        dataset.id,
        filename="参考依据.txt",
        text="参考依据正文",
        title="参考依据",
    )
    tasks = TaskService(store)
    task = _confirm_review_task(
        store,
        tasks,
        project,
        dataset.id,
        "请成员甲审阅《年度方案》\n约束: 只指出问题\n清单:\n- 核对数字\n结果放到 项目资料",
        "snap-human",
    )
    snapshot = tasks.prepare_task_input_dataset(
        task["id"], owner_id, reference_document_ids=[reference.document["id"]]
    )
    assert snapshot["article_content_hash"] == article.version["content_hash"]
    assert snapshot["article_document_id"] == article.document["id"]
    assert len(snapshot["references"]) == 1
    assert snapshot["references"][0]["source_document_id"] == reference.document["id"]
    assert snapshot["acl"]["permissions"] == ["read"]
    assert snapshot["acl"]["active"] is True
    assert snapshot["dataset_id"] != dataset.id

    replay = tasks.prepare_task_input_dataset(task["id"], owner_id)
    assert replay["id"] == snapshot["id"]
    assert replay["dataset_id"] == snapshot["dataset_id"]
    assert replay["idempotent_replay"] is True

    perms = service.effective_permissions(member.id, snapshot["dataset_id"])
    assert perms == frozenset({"read"})
    with store.session() as db:
        grants = db.scalars(
            select(AclGrant).where(AclGrant.dataset_id == snapshot["dataset_id"])
        ).all()
        assert len(grants) == 1
        assert grants[0].user_id == member.id
        assert grants[0].revoked_at is None
    raw, meta = articles.read_original(member.id, snapshot["article_snapshot_document_id"], 1)
    assert hashlib.sha256(raw).hexdigest() == snapshot["article_content_hash"]
    assert meta["version"] == 1
    ref_raw, _ = articles.read_original(
        member.id, snapshot["references"][0]["snapshot_document_id"], 1
    )
    assert ref_raw == "参考依据正文".encode()
    with pytest.raises(ForbiddenError):
        articles.import_document(
            member.id, snapshot["dataset_id"], filename="tamper.txt", text="tamper"
        )

    other = make_member(store, owner_id, "other@dushu.test", "成员乙")["user"]
    other_project = service.create_project(other.id, "其他项目")
    other_dataset = service.create_dataset(
        other.id, project_id=other_project.id, display_name="其他资料"
    )
    foreign = articles.import_document(
        other.id, other_dataset.id, filename="外部.txt", text="外部资料", title="外部"
    )
    foreign_task = _confirm_review_task(
        store,
        tasks,
        project,
        dataset.id,
        "请成员甲审阅《年度方案》\n约束: 只指出问题\n清单:\n- 核对数字\n结果放到 项目资料",
        "snap-foreign",
    )
    with pytest.raises(ForbiddenError):
        tasks.prepare_task_input_dataset(
            foreign_task["id"], owner_id, reference_document_ids=[foreign.document["id"]]
        )
    with store.session() as db:
        assert (
            db.scalar(select(TaskSnapshot).where(TaskSnapshot.task_id == foreign_task["id"]))
            is None
        )


def test_ai_assignee_reads_snapshot_never_project_original(store, service, owner, project, dataset):
    owner_id = owner["user"].id
    ai = auth.create_ai_identity(store, actor_user_id=owner_id, display_name="核对助手")
    articles = DocumentService(store)
    article = articles.import_document(
        owner_id,
        dataset.id,
        filename="年度方案.txt",
        text="年度方案正文",
        title="年度方案",
    )
    tasks = TaskService(store)
    task = _confirm_review_task(
        store,
        tasks,
        project,
        dataset.id,
        "请核对助手审阅《年度方案》\n约束: 不修改原文\n清单:\n- 核对引用",
        "snap-ai",
    )
    assert task["assignee_user_id"] == ai.id
    assert task["snapshot_required"] is True
    snapshot = tasks.prepare_task_input_dataset(task["id"], owner_id)
    assert snapshot["acl"]["assignee_user_id"] == ai.id
    assert service.effective_permissions(ai.id, snapshot["dataset_id"]) == frozenset({"read"})
    assert service.effective_permissions(ai.id, dataset.id) == frozenset()
    with pytest.raises(ForbiddenError):
        articles.read_original(ai.id, article.document["id"], 1)
    raw, _ = articles.read_original(ai.id, snapshot["article_snapshot_document_id"], 1)
    assert raw == "年度方案正文".encode()
    with pytest.raises(ForbiddenError):
        articles.import_document(ai.id, snapshot["dataset_id"], filename="x.txt", text="x")
    review = ReviewService(store).get_review(ai.id, task["id"])
    assert review["snapshot"]["dataset_id"] == snapshot["dataset_id"]
    assert review["snapshot"]["article_content_hash"] == article.version["content_hash"]
    assert SnapshotService(store).snapshot_view(ai.id, task["id"])["id"] == snapshot["id"]
    assert PermissionService(store).effective_permissions(ai.id, dataset.id) == frozenset()
