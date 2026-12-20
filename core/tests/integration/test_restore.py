"""Isolated restore, ledger replay and activation checks (Step 12b)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.backup import BackupService, BackupVerificationError
from app.deletion import DeletionService
from app.documents import DocumentService
from app.errors import ForbiddenError, NotFoundError, ValidationError
from app.memory import MemoryService
from app.models import Document, DocumentVersion, Session, User
from app.restore import RESTORE_STATE_FILE, RestoreService
from app.storage import MetadataStore
from tests.conftest import make_member


def _seed(store, owner, project, dataset):
    documents = DocumentService(store)
    source_text = "恢复测试正文: 删除后不得复活。"
    submission = documents.import_document(
        owner["user"].id,
        dataset.id,
        filename="restore-source.md",
        media_type="text/markdown",
        text=source_text,
        title="恢复测试原件",
    )
    documents.process_pending()
    detail = documents.get_document(owner["user"].id, submission.document["id"])
    chunk = detail["versions"][0]["chunks"][0]
    memory = MemoryService(store)
    preview = memory.preview_save(
        owner["user"].id,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="decision",
        text="恢复测试事实不得复活",
        fact_key="restore.fact",
        source_chunk_id=chunk["id"],
    )
    memory.confirm_save(owner["user"].id, preview["preview_id"])
    keep = documents.import_document(
        owner["user"].id,
        dataset.id,
        filename="keep-source.md",
        media_type="text/markdown",
        text="保留文档正文。",
        title="保留原件",
    )
    documents.process_pending()
    return submission.document["id"], keep.document["id"], chunk["id"]


def test_restore_replays_deletion_ledger_before_activation_and_keeps_live_store_isolated(
    store, owner, project, dataset, tmp_path
):
    uid = owner["user"].id
    deleted_doc, keep_doc, _ = _seed(store, owner, project, dataset)
    member = make_member(store, uid, "restore-member@dushu.test", "恢复成员")
    deletion = DeletionService(store)
    # Logical-only delete persists the receipt while the document is still present,
    # so a pre-delete backup would resurrect it without ledger replay.
    deletion.request_delete(uid, deleted_doc, process=False)
    backup_dir = tmp_path / "backups"
    backup = BackupService(store, backup_dir=backup_dir).create_backup(uid, kind="manual")
    target = tmp_path / "restore-stage"

    service = RestoreService(store, backup_dir=backup_dir)
    result = service.restore_backup(uid, backup["backup_id"], target)
    assert result["status"] == "restored"
    assert result["activated"] is False
    assert result["members_access_ready"] is True
    reconciliation = result["reconciliation"]
    assert reconciliation["consistent"] is True
    assert reconciliation["counts_match"] is True
    assert reconciliation["source_files_bad"] == 0
    assert reconciliation["orphan_versions"] == 0
    assert reconciliation["orphan_chunks"] == 0
    assert reconciliation["source_files_ok"] >= 1
    replay = result["replay"]
    assert replay["replayed_receipts"] >= 1
    assert replay["removed_documents"] == 1
    assert replay["removed_files"] >= 1
    assert replay["removed_memory_entries"] >= 1
    assert replay["revoked_sessions"] >= 1
    assert result["restored_counts"]["documents"] == result["manifest_counts"]["documents"] - 1
    assert 0 <= result["rpo_seconds"] <= 86400
    assert 0 <= result["rto_seconds"] <= 7200
    assert result["rpo_within_24h"] is True
    assert result["rto_within_2h"] is True
    assert (target / "metadata.db").is_file()
    assert (target / RESTORE_STATE_FILE).is_file()
    assert not any((target / "documents").rglob("*restore-source*"))

    restored = MetadataStore(db_path=target / "metadata.db", key_path=store.key_path)
    try:
        with restored.session() as db:
            assert db.get(Document, deleted_doc) is None
            assert db.get(Document, keep_doc) is not None
            assert db.scalars(select(DocumentVersion)).all() != []
            member_row = db.get(User, member["user"].id)
            assert member_row is not None
            assert int(member_row.permission_version or 0) >= 1
            active_sessions = list(
                db.scalars(
                    select(Session).where(
                        Session.user_id == member["user"].id, Session.revoked_at.is_(None)
                    )
                )
            )
            assert active_sessions == []
    finally:
        restored.close()

    # The live store is untouched while restore stays isolated.
    with store.session() as db:
        assert db.get(Document, deleted_doc) is not None

    active_dir = tmp_path / "active-data"
    active_dir.mkdir()
    (active_dir / "old-marker.txt").write_text("pre-restore", encoding="utf-8")
    activation = service.activate_restored(uid, target, active_dir)
    assert activation["activated"] is True
    assert activation["members_access_ready"] is True
    assert (active_dir / "metadata.db").is_file()
    assert activation["previous_active_dir"] is not None
    previous = (
        active_dir.parent / str(activation["previous_active_dir"]).split("/")[-1].split("\\")[-1]
    )
    assert (previous / "old-marker.txt").is_file()


def test_restore_rejects_corruption_unauthorized_and_unsafe_targets(
    store, owner, dataset, tmp_path
):
    uid = owner["user"].id
    member = make_member(store, uid, "restore-denied@dushu.test", "拒绝成员")
    backup_dir = tmp_path / "backups"
    backup = BackupService(store, backup_dir=backup_dir).create_backup(uid, kind="manual")
    service = RestoreService(store, backup_dir=backup_dir)

    with pytest.raises(ForbiddenError):
        service.restore_backup(member["user"].id, backup["backup_id"], tmp_path / "denied")
    with pytest.raises(NotFoundError):
        service.restore_backup(uid, "missing-backup", tmp_path / "missing")
    with pytest.raises(ValidationError):
        service.restore_backup(uid, backup["backup_id"], store.data_dir / "inside-live")

    non_empty = tmp_path / "non-empty"
    non_empty.mkdir()
    (non_empty / "already.txt").write_text("occupied", encoding="utf-8")
    with pytest.raises(ValidationError):
        service.restore_backup(uid, backup["backup_id"], non_empty)

    archive = backup_dir / backup["relative_path"]
    data = bytearray(archive.read_bytes())
    data[-1] ^= 0xFF
    archive.write_bytes(bytes(data))
    tampered_target = tmp_path / "tampered-target"
    with pytest.raises(BackupVerificationError):
        service.restore_backup(uid, backup["backup_id"], tampered_target)
    assert not tampered_target.exists()
