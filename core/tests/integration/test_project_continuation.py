"""Persisted project continuation: decisions, open items, progress and next action (Step 06)."""

from __future__ import annotations

import pytest

from app.answers import ContinuityService
from app.documents import DocumentService
from app.errors import ForbiddenError
from app.permissions import PermissionService
from tests.conftest import make_member


def test_continuation_persists_only_recorded_state_and_preserves_superseded_decisions(
    store, owner, project, dataset, tmp_path
):
    uid = owner["user"].id
    documents = DocumentService(store, data_dir=tmp_path / "space-data")
    submission = documents.import_document(
        uid,
        dataset.id,
        filename="decision.md",
        media_type="text/markdown",
        text="预算上限调整为 38 万元。\n\n施工队报价对比尚未完成, 截止 12 月 20 日。",
    )
    documents.process_pending()
    chunk_ids = [
        chunk["id"]
        for chunk in documents.get_document(uid, submission.document["id"])["versions"][0]["chunks"]
    ]
    first_chunk = chunk_ids[0]
    service = ContinuityService(store)

    goal = service.record_item(uid, project.id, kind="goal", text="12 月 28 日前完成二层结构复核")
    old_decision = service.record_item(uid, project.id, kind="decision", text="预算上限为 32 万元")
    new_decision = service.record_item(
        uid,
        project.id,
        kind="decision",
        text="预算上限调整为 38 万元",
        source_chunk_id=first_chunk,
        supersedes_id=old_decision["id"],
    )
    open_item = service.record_item(
        uid, project.id, kind="open_item", text="南侧露台防水做法待表决", status="disputed"
    )
    service.record_item(uid, project.id, kind="progress", text="完成一层结构复核")
    service.record_item(uid, project.id, kind="progress", text="完成二层结构初稿")
    next_action = service.record_item(
        uid, project.id, kind="next_action", text="核对施工队报价并锁定施工队"
    )

    state = service.get_continuity(uid, project.id)
    assert state["has_state"] is True and state["has_current_state"] is True
    assert state["goal"]["id"] == goal["id"]
    decisions = {item["id"]: item for item in state["decisions"]}
    assert decisions[old_decision["id"]]["status"] == "superseded"
    assert decisions[old_decision["id"]]["superseded_by_id"] == new_decision["id"]
    assert decisions[new_decision["id"]]["status"] == "current"
    assert decisions[new_decision["id"]]["source_chunk_id"] == first_chunk
    assert decisions[new_decision["id"]]["source_document_id"] == submission.document["id"]
    assert state["open_items"][0]["status"] == "disputed"
    assert [item["text"] for item in state["recent_progress"]] == [
        "完成一层结构复核",
        "完成二层结构初稿",
    ]
    assert state["next_action"]["id"] == next_action["id"]

    continued = service.continue_work(uid, project.id)
    assert continued["refused"] is False
    assert "12 月 28 日前完成二层结构复核" in continued["text"]
    assert "预算上限调整为 38 万元" in continued["text"]
    assert "核对施工队报价并锁定施工队" in continued["text"]
    # Superseded decision stays in the state view but is not presented as current guidance.
    assert "预算上限为 32 万元" not in continued["text"]
    assert [source["chunk_id"] for source in continued["sources"]] == [first_chunk]
    assert open_item["status"] == "disputed"


def test_continuation_never_infers_missing_state_from_chat(store, owner, project, dataset):
    service = ContinuityService(store)
    uid = owner["user"].id
    empty = service.continue_work(uid, project.id)
    assert empty["refused"] is True
    assert empty["text"] == "no persisted project state"
    assert empty["state"]["goal"] is None and empty["state"]["next_action"] is None

    service.record_item(uid, project.id, kind="goal", text="先完成运行时门禁")
    partial = service.continue_work(uid, project.id)
    assert partial["refused"] is False
    assert partial["state"]["next_action"] is None
    assert "尚无已记录的建议下一步" in partial["text"]
    assert "先完成运行时门禁" in partial["text"]


def test_continuation_enforces_project_permission_and_rejects_foreign_dataset(
    store, owner, project, dataset
):
    uid = owner["user"].id
    member = make_member(store, uid, "reader@dushu.test", "只读成员")
    member_id = member["user"].id
    service = ContinuityService(store)
    service.record_item(uid, project.id, kind="goal", text="只允许授权成员读取")

    with pytest.raises(ForbiddenError):
        service.get_continuity(member_id, project.id)
    with pytest.raises(ForbiddenError):
        service.record_item(member_id, project.id, kind="goal", text="越权写入")

    PermissionService(store).grant(uid, dataset.id, member_id, permissions=["read"])
    assert service.get_continuity(member_id, project.id)["goal"]["text"] == "只允许授权成员读取"
    with pytest.raises(ForbiddenError):
        service.record_item(member_id, project.id, kind="goal", text="仍不能写入")

    other_project = PermissionService(store).create_project(uid, "其他项目")
    with pytest.raises(ForbiddenError):
        service.record_item(
            uid, project.id, kind="goal", text="跨项目数据集", dataset_id=other_project.id
        )
