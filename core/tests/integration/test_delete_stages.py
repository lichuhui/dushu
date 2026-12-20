"""Staged deletion receipts, thirty targets and honest physical-erasure states (Step 11b)."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select

from app.backup import BackupService
from app.deletion import DELETE_STAGES, DeletionService
from app.documents import DocumentService
from app.errors import ForbiddenError, NotFoundError
from app.memory import MemoryService
from app.models import BackupSnapshot, Document, DocumentChunk, DocumentVersion, MemoryEntry
from app.retrieval import RetrievalService, resolve_scope
from tests.conftest import make_member


def _import_document(store, owner, dataset, *, index: int):
    documents = DocumentService(store)
    submission = documents.import_document(
        owner["user"].id,
        dataset.id,
        filename=f"target-{index}.md",
        media_type="text/markdown",
        text=f"唯一目标内容第 {index} 号, 预算 38 万元。",
        title=f"目标文档 {index}",
    )
    return documents, submission


def _stage_map(receipt):
    return {stage["stage"]: stage for stage in receipt["stages"]}


def test_thirty_deleted_targets_are_unsearchable_with_all_stages_completed(
    store, owner, project, dataset
):
    uid = owner["user"].id
    documents = DocumentService(store)
    submissions = [_import_document(store, owner, dataset, index=index) for index in range(30)]
    documents.process_pending()
    doc_ids = []
    hashes = []
    paths = []
    first_chunk_id = None
    for index, (docs, submission) in enumerate(submissions):
        doc_id = submission.document["id"]
        detail = docs.get_document(uid, doc_id)
        assert detail["status"] == "ready"
        doc_ids.append(doc_id)
        hashes.append(detail["current_hash"])
        with store.session() as db:
            version = db.get(DocumentVersion, detail["versions"][0]["id"])
            assert version is not None
            path = docs._version_path(version)
            assert path.is_file()
            paths.append(path)
        if index == 0:
            first_chunk_id = detail["versions"][0]["chunks"][0]["id"]
    assert first_chunk_id is not None
    memory = MemoryService(store)
    preview = memory.preview_save(
        uid,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="decision",
        text="预算为 38 万元",
        fact_key="budget",
        source_chunk_id=first_chunk_id,
    )
    confirmed = memory.confirm_save(uid, preview["preview_id"])
    assert confirmed["entry"]["source_document_id"] == doc_ids[0]

    scope = resolve_scope(store, uid, project.id, [dataset.id])
    retrieval = RetrievalService(store)
    before = retrieval.search(scope, "唯一目标内容", route="lexical", limit=50)
    assert any(item["document_id"] == doc_ids[0] for item in before["evidence"])
    assert before["ready_document_count"] >= 30

    service = DeletionService(store)
    for index, doc_id in enumerate(doc_ids):
        receipt = service.request_delete(uid, doc_id)
        assert receipt["status"] == "completed", receipt
        assert receipt["logical_deletion_complete"] is True
        assert receipt["physical_erasure_complete"] is True
        assert receipt["content_hash"] == hashes[index]
        stages = _stage_map(receipt)
        assert tuple(stages) == DELETE_STAGES
        assert all(stage["status"] == "completed" for stage in stages.values())
        assert stages["logical_delete"]["result"]["logical_deleted_documents"] == 1
        assert stages["original_copy_deletion"]["result"]["deleted_files"] == 1
        compaction = stages["physical_compaction"]["result"]
        assert compaction["removed_documents"] == 1
        assert compaction["vacuumed"] is True
        backup = stages["backup_rotation"]["result"]
        assert backup["backup_files_present"] == 0
        assert backup["rotated_backups"] == 0
        assert backup["detail"] == "no_backups_found"
        with pytest.raises(NotFoundError):
            docs_detail = docs.get_document(uid, doc_id)
            assert docs_detail is None
        assert paths[index] and not paths[index].exists()
        with store.session() as db:
            assert db.get(Document, doc_id) is None
            assert (
                db.scalar(select(DocumentChunk.id).where(DocumentChunk.document_id == doc_id))
                is None
            )
            assert (
                db.scalar(select(DocumentVersion.id).where(DocumentVersion.document_id == doc_id))
                is None
            )

    after = retrieval.search(scope, "唯一目标内容", route="lexical", limit=50)
    assert all(item["document_id"] not in doc_ids for item in after["evidence"])
    assert after["evidence"] == []
    with store.session() as db:
        remaining_memory = list(
            db.scalars(select(MemoryEntry).where(MemoryEntry.source_document_id == doc_ids[0]))
        )
        assert remaining_memory == []
    receipts = service.list_receipts(uid)
    assert len(receipts) == 30
    assert all(item["status"] == "completed" for item in receipts)


def test_failed_backup_rotation_is_incomplete_and_retry_completes_honestly(
    store, owner, project, dataset, tmp_path
):
    uid = owner["user"].id
    docs, submission = _import_document(store, owner, dataset, index=1)
    docs.process_pending()
    doc_id = submission.document["id"]
    backup_dir = tmp_path / "custom-backups"
    backup_dir.mkdir()
    backup_file = backup_dir / "backup-2026.tar"
    backup_file.write_bytes(b"backup contains pre-deletion bytes")
    service = DeletionService(store, backup_dir=backup_dir)

    pending = service.request_delete(uid, doc_id, process=False)
    assert pending["status"] == "pending"
    assert pending["logical_deletion_complete"] is False
    assert pending["physical_erasure_complete"] is False
    assert all(stage["status"] == "pending" for stage in pending["stages"])
    assert pending.get("document_id") is None
    assert pending.get("title") is None
    detail = docs.get_document(uid, doc_id)
    assert detail["status"] == "ready"

    failed = service.process_receipt(pending["receipt_id"], actor_user_id=uid)
    assert failed["status"] == "incomplete"
    assert failed["logical_deletion_complete"] is True
    assert failed["physical_erasure_complete"] is False
    stages = _stage_map(failed)
    assert stages["logical_delete"]["status"] == "completed"
    assert stages["original_copy_deletion"]["status"] == "completed"
    assert stages["physical_compaction"]["status"] == "completed"
    backup_stage = stages["backup_rotation"]
    assert backup_stage["status"] == "failed"
    assert backup_stage["error_category"] == "backup_rotation_unavailable"
    assert backup_stage["attempts"] == 1
    assert backup_file.exists()

    backup_file.unlink()
    retried = service.retry_receipt(uid, pending["receipt_id"])
    assert retried["status"] == "completed"
    assert retried["physical_erasure_complete"] is True
    retried_stage = _stage_map(retried)["backup_rotation"]
    assert retried_stage["status"] == "completed"
    assert retried_stage["attempts"] == 2
    assert retried_stage["result"]["backup_files_present"] == 0
    assert docs._records_root().exists()


def test_delete_requires_owner_and_unknown_receipt_is_not_found(store, owner, project, dataset):
    uid = owner["user"].id
    docs, submission = _import_document(store, owner, dataset, index=2)
    docs.process_pending()
    member = make_member(store, uid, "delete-member@dushu.test", "普通成员")["user"]
    service = DeletionService(store)
    with pytest.raises(ForbiddenError):
        service.request_delete(member.id, submission.document["id"])
    with pytest.raises(ForbiddenError):
        service.list_receipts(member.id)
    with pytest.raises(ForbiddenError):
        service.replay_ledger_on_restore(member.id)
    with pytest.raises(NotFoundError):
        service.request_delete(uid, "missing-document")
    with pytest.raises(NotFoundError):
        service.get_receipt(uid, "missing-receipt")
    assert Path(store.data_dir).exists()


def test_backup_rotation_removes_managed_snapshots_before_physical_completion(
    store, owner, dataset, tmp_path
):
    uid = owner["user"].id
    docs, submission = _import_document(store, owner, dataset, index=3)
    docs.process_pending()
    doc_id = submission.document["id"]
    backup_dir = tmp_path / "managed-backups"
    backups = BackupService(store, backup_dir=backup_dir)
    created = backups.create_backup(uid, kind="manual")
    archive = backup_dir / created["relative_path"]
    assert archive.is_file()
    assert backups.list_backups(uid)[0]["backup_id"] == created["backup_id"]

    service = DeletionService(store, backup_dir=backup_dir)
    receipt = service.request_delete(uid, doc_id)
    assert receipt["status"] == "completed"
    assert receipt["physical_erasure_complete"] is True
    backup_stage = _stage_map(receipt)["backup_rotation"]
    assert backup_stage["status"] == "completed"
    assert backup_stage["result"]["backup_files_present"] == 1
    assert backup_stage["result"]["rotated_backups"] == 1
    assert backup_stage["result"]["detail"] == "managed_backups_rotated"
    assert not archive.exists()
    with store.session() as db:
        assert db.scalars(select(BackupSnapshot)).all() == []
    assert docs._records_root().exists() is True
    assert backups.list_backups(uid) == []
