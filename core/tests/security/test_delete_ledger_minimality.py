"""Deletion ledger minimality and sensitive-material exclusion (Step 11b, SEC-008)."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import inspect, select

from app.deletion import DeletionService
from app.documents import DocumentService
from app.errors import ForbiddenError
from app.models import AuditEvent, DeletionReceipt
from tests.conftest import make_member


def test_deletion_ledger_stores_only_hash_time_status_and_stage_results(
    store, owner, project, dataset
):
    uid = owner["user"].id
    documents = DocumentService(store)
    sentinel = "账本最小化哨兵文本XYZ"
    title = "机密标题ABC"
    filename = "secret-name-QQQ.md"
    submission = documents.import_document(
        uid,
        dataset.id,
        filename=filename,
        media_type="text/markdown",
        text=f"{sentinel}, 不可写入最小化账本。",
        title=title,
    )
    documents.process_pending()
    doc_id = submission.document["id"]
    detail = documents.get_document(uid, doc_id)
    content_hash = detail["current_hash"]
    member = make_member(store, uid, "ledger-member@dushu.test", "账本成员")["user"]

    service = DeletionService(store)
    pending = service.request_delete(uid, doc_id, process=False)
    assert pending["status"] == "pending"
    assert pending["physical_erasure_complete"] is False
    receipt = service.process_receipt(pending["receipt_id"], actor_user_id=uid)
    assert receipt["status"] == "completed"
    assert receipt["physical_erasure_complete"] is True

    columns = [column["name"] for column in inspect(store.engine).get_columns("deletion_receipts")]
    assert columns == ["id", "content_hash", "deleted_at", "status", "stages"]
    with store.session() as db:
        row = db.get(DeletionReceipt, pending["receipt_id"])
        assert row is not None
        assert row.content_hash == content_hash
        assert row.deleted_at is not None
        assert row.status == "completed"
        ledger_dump = json.dumps(
            {
                "id": row.id,
                "content_hash": row.content_hash,
                "deleted_at": row.deleted_at.isoformat(),
                "status": row.status,
                "stages": row.stages,
            },
            ensure_ascii=False,
        )
        for sensitive in (
            sentinel,
            title,
            filename,
            doc_id,
            dataset.id,
            project.id,
            uid,
            member.id,
            str(store.data_dir),
        ):
            assert sensitive not in ledger_dump
        assert "document_id" not in ledger_dump
        assert "relative_path" not in ledger_dump
        stage_names = [item["stage"] for item in row.stages]
        assert stage_names == [
            "logical_delete",
            "cache_cleanup",
            "index_removal",
            "original_copy_deletion",
            "physical_compaction",
            "backup_rotation",
        ]
        assert all(item["status"] == "completed" for item in row.stages)
        audits = list(
            db.scalars(select(AuditEvent).where(AuditEvent.target_type == "deletion_receipt"))
        )
        assert audits
        audit_dump = json.dumps(
            [
                {
                    "action": item.action,
                    "target_id": item.target_id,
                    "detail": item.detail,
                }
                for item in audits
            ],
            ensure_ascii=False,
        )
        for sensitive in (sentinel, title, filename, doc_id, dataset.id, project.id, uid):
            assert sensitive not in audit_dump

    for operation in (
        lambda: service.list_receipts(member.id),
        lambda: service.get_receipt(member.id, pending["receipt_id"]),
        lambda: service.retry_receipt(member.id, pending["receipt_id"]),
        lambda: service.replay_ledger_on_restore(member.id),
    ):
        with pytest.raises(ForbiddenError):
            operation()
