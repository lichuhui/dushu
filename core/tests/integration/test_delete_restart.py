"""Interrupted deletion restart, safe retry and restore ledger replay (Step 11b)."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from sqlalchemy import select

from app.deletion import DeletionService
from app.documents import DocumentService
from app.memory import MemoryService
from app.models import (
    DeletionReceipt,
    Document,
    DocumentChunk,
    DocumentVersion,
    MemoryEntry,
    Session,
    User,
)
from app.retrieval import RetrievalService, resolve_scope
from app.storage import MetadataStore
from tests.conftest import make_member


def _seed_doc(store, owner, dataset, *, text: str, title: str = "重启测试文档"):
    documents = DocumentService(store)
    submission = documents.import_document(
        owner["user"].id,
        dataset.id,
        filename="restart-target.md",
        media_type="text/markdown",
        text=text,
        title=title,
    )
    return documents, submission


def test_interrupted_receipt_resumes_from_persisted_stage_on_new_service(store, owner, dataset):
    uid = owner["user"].id
    documents, submission = _seed_doc(store, owner, dataset, text="分段中断测试内容 42。")
    documents.process_pending()
    doc_id = submission.document["id"]
    detail = documents.get_document(uid, doc_id)
    with store.session() as db:
        version = db.get(DocumentVersion, detail["versions"][0]["id"])
        assert version is not None
        path = documents._version_path(version)
    assert path.is_file()

    first = DeletionService(store)
    pending = first.request_delete(uid, doc_id, process=False)
    partial = first.process_receipt(pending["receipt_id"], actor_user_id=uid, max_stages=2)
    assert partial["status"] == "in_progress"
    assert partial["logical_deletion_complete"] is True
    assert partial["physical_erasure_complete"] is False
    stages = {item["stage"]: item for item in partial["stages"]}
    assert stages["logical_delete"]["status"] == "completed"
    assert stages["cache_cleanup"]["status"] == "completed"
    assert stages["index_removal"]["status"] == "pending"
    assert stages["original_copy_deletion"]["status"] == "pending"
    assert stages["physical_compaction"]["status"] == "pending"
    assert stages["backup_rotation"]["status"] == "pending"
    assert path.is_file()
    with store.session() as db:
        doc = db.get(Document, doc_id)
        assert doc is not None and doc.status == "deleted"

    fresh = DeletionService(store)
    recovered = fresh.recover_incomplete()
    completed = next(item for item in recovered if item["receipt_id"] == pending["receipt_id"])
    assert completed["status"] == "completed"
    assert completed["physical_erasure_complete"] is True
    resumed_stages = {item["stage"]: item for item in completed["stages"]}
    assert all(item["status"] == "completed" for item in resumed_stages.values())
    assert resumed_stages["logical_delete"]["attempts"] == 1
    assert resumed_stages["cache_cleanup"]["attempts"] == 1
    assert resumed_stages["index_removal"]["attempts"] == 1
    assert not path.exists()
    with store.session() as db:
        assert db.get(Document, doc_id) is None


class FlakyForgetAdapter:
    def __init__(self) -> None:
        self.calls = 0
        self.fail = True

    def forget(self, actor_user_id: str, dataset_id: str, data_id: str):
        del actor_user_id, dataset_id
        self.calls += 1
        if self.fail:
            raise RuntimeError("transient forget failure")
        return {"forgotten": data_id}


def test_failed_index_removal_retries_without_losing_or_claiming_progress(store, owner, dataset):
    uid = owner["user"].id
    documents, submission = _seed_doc(store, owner, dataset, text="缓存与索引删除重试内容 77。")
    documents.process_pending()
    doc_id = submission.document["id"]
    detail = documents.get_document(uid, doc_id)
    data_id = str(uuid.uuid4())
    with store.session() as db:
        chunk = db.get(DocumentChunk, detail["versions"][0]["chunks"][0]["id"])
        assert chunk is not None
        chunk.cognee_data_id = data_id
        version = db.get(DocumentVersion, detail["versions"][0]["id"])
        assert version is not None
        path = documents._version_path(version)

    adapter = FlakyForgetAdapter()
    service = DeletionService(store, adapter=adapter)
    failed = service.request_delete(uid, doc_id)
    assert failed["status"] == "incomplete"
    assert failed["physical_erasure_complete"] is False
    stages = {item["stage"]: item for item in failed["stages"]}
    assert stages["logical_delete"]["status"] == "completed"
    assert stages["cache_cleanup"]["status"] == "completed"
    index_stage = stages["index_removal"]
    assert index_stage["status"] == "failed"
    assert index_stage["error_category"] == "stage_exception"
    assert index_stage["attempts"] == 1
    assert stages["original_copy_deletion"]["status"] == "pending"
    assert adapter.calls == 1
    assert path.is_file()
    with store.session() as db:
        assert db.get(DocumentChunk, chunk.id) is not None

    adapter.fail = False
    retried = service.retry_receipt(uid, failed["receipt_id"])
    assert retried["status"] == "completed"
    assert retried["physical_erasure_complete"] is True
    retried_stages = {item["stage"]: item for item in retried["stages"]}
    assert retried_stages["index_removal"]["attempts"] == 2
    assert retried_stages["index_removal"]["status"] == "completed"
    assert retried_stages["index_removal"]["result"]["forgotten_data_ids"] == 1
    assert retried_stages["index_removal"]["result"]["external_adapter"] == "forgotten"
    assert retried_stages["index_removal"]["result"]["removed_chunks"] == 1
    assert adapter.calls == 2
    assert not path.exists()
    with store.session() as db:
        assert db.get(DocumentChunk, chunk.id) is None
        assert db.get(Document, doc_id) is None


def test_restore_replay_removes_resurrected_content_and_revokes_member_access_before_ready(
    store, owner, project, dataset, tmp_path
):
    uid = owner["user"].id
    documents, submission = _seed_doc(
        store, owner, dataset, text="恢复测试原文 sentinel 只应被删除一次。", title="恢复测试原件"
    )
    documents.process_pending()
    doc_id = submission.document["id"]
    detail = documents.get_document(uid, doc_id)
    chunk_id = detail["versions"][0]["chunks"][0]["id"]
    with store.session() as db:
        version = db.get(DocumentVersion, detail["versions"][0]["id"])
        assert version is not None
        original_path = documents._version_path(version)
    original_bytes = original_path.read_bytes()
    memory = MemoryService(store)
    preview = memory.preview_save(
        uid,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="decision",
        text="预算为 38 万元",
        fact_key="budget",
        source_chunk_id=chunk_id,
    )
    memory.confirm_save(uid, preview["preview_id"])
    member = make_member(store, uid, "restore-member@dushu.test", "恢复成员")
    member_id = member["user"].id
    with store.session() as db:
        member_row = db.get(User, member_id)
        assert member_row is not None
        permission_version_before = member_row.permission_version
        member_sessions = list(db.scalars(select(Session).where(Session.user_id == member_id)))
        assert member_sessions and all(row.revoked_at is None for row in member_sessions)

    data_dir = Path(store.data_dir)
    backup = tmp_path / "pre-delete-backup"
    backup.mkdir()
    store.close()
    shutil.copy2(store.db_path, backup / "metadata.db")
    shutil.copy2(store.key_path, backup / "master.key")
    shutil.copytree(data_dir / "documents", backup / "documents")
    # Reopen the same store for the deletion and simulated restore.
    reopened = MetadataStore(data_dir=data_dir)
    try:
        service = DeletionService(reopened)
        receipt = service.request_delete(uid, doc_id)
        assert receipt["status"] == "completed"
        assert not original_path.exists()
        with reopened.session() as db:
            assert db.get(Document, doc_id) is None
            assert (
                db.scalar(select(MemoryEntry.id).where(MemoryEntry.source_document_id == doc_id))
                is None
            )
        scope = resolve_scope(reopened, uid, project.id, [dataset.id])
        assert (
            RetrievalService(reopened).search(scope, "恢复测试原文", route="lexical")["evidence"]
            == []
        )
        with reopened.session() as db:
            ledger = db.scalar(select(DeletionReceipt))
            assert ledger is not None
            ledger_snapshot = {
                "id": ledger.id,
                "content_hash": ledger.content_hash,
                "deleted_at": ledger.deleted_at,
                "status": ledger.status,
                "stages": ledger.stages,
            }
    finally:
        reopened.close()

    # Simulate restoring a pre-deletion backup snapshot over the data directory.
    shutil.copy2(backup / "metadata.db", store.db_path)
    shutil.copy2(backup / "master.key", store.key_path)
    for suffix in ("-wal", "-shm"):
        candidate = store.db_path.with_name(store.db_path.name + suffix)
        candidate.unlink(missing_ok=True)
    if (data_dir / "documents").exists():
        shutil.rmtree(data_dir / "documents")
    shutil.copytree(backup / "documents", data_dir / "documents")
    restored = MetadataStore(data_dir=data_dir)
    try:
        restored_docs = DocumentService(restored)
        resurrected = restored_docs.get_document(uid, doc_id)
        assert resurrected["current_hash"] == detail["current_hash"]
        assert original_path.read_bytes() == original_bytes
        # Step 12 preserves the deletion ledger across backup restore; replay it now.
        with restored.session() as db:
            db.add(DeletionReceipt(**ledger_snapshot))
        scope = resolve_scope(restored, uid, project.id, [dataset.id])
        before = RetrievalService(restored).search(scope, "恢复测试原文", route="lexical")
        assert any(item["document_id"] == doc_id for item in before["evidence"])

        replayed = DeletionService(restored).replay_ledger_on_restore(uid)
        assert replayed["replayed_receipts"] == 1
        assert replayed["removed_documents"] == 1
        assert replayed["removed_files"] >= 1
        assert replayed["removed_memory_entries"] >= 1
        assert replayed["revoked_sessions"] >= 1
        assert replayed["invalidated_users"] >= 1
        assert replayed["members_access_ready"] is True
        assert not original_path.exists()
        with restored.session() as db:
            assert db.get(Document, doc_id) is None
            assert (
                db.scalar(select(MemoryEntry.id).where(MemoryEntry.source_document_id == doc_id))
                is None
            )
            ledger = db.scalar(select(DeletionReceipt))
            assert ledger is not None
            assert ledger.content_hash == detail["current_hash"]
            member_row = db.get(User, member_id)
            assert member_row is not None
            assert member_row.permission_version == permission_version_before + 1
            member_sessions = list(db.scalars(select(Session).where(Session.user_id == member_id)))
            assert member_sessions and all(row.revoked_at is not None for row in member_sessions)
        after = RetrievalService(restored).search(scope, "恢复测试原文", route="lexical")
        assert after["evidence"] == []

        second = DeletionService(restored).replay_ledger_on_restore(uid)
        assert second["removed_documents"] == 0
        assert second["removed_files"] == 0
        assert second["members_access_ready"] is True
    finally:
        restored.close()
    store.close()
