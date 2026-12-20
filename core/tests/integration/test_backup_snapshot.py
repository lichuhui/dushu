"""Encrypted consistent backups, retention and honest failure (Step 12a)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.backup import (
    BackupFailure,
    BackupService,
    open_backup_archive,
)
from app.documents import DocumentService
from app.errors import ForbiddenError, NotFoundError
from app.storage import MetadataStore
from tests.conftest import make_member


def _seed_document(store, owner, dataset):
    service = DocumentService(store)
    text = "备份机密正文: 仅加密归档可解密。"
    submission = service.import_document(
        owner["user"].id,
        dataset.id,
        filename="backup-source.md",
        media_type="text/markdown",
        text=text,
        title="备份来源原件",
    )
    service.process_pending()
    return text, submission.document["id"]


def test_backup_roundtrips_encrypted_archive_without_plaintext_or_key(
    store, owner, dataset, tmp_path
):
    uid = owner["user"].id
    text, document_id = _seed_document(store, owner, dataset)
    backup_dir = tmp_path / "backups"
    service = BackupService(store, backup_dir=backup_dir)
    created = service.create_backup(uid, kind="manual")
    assert created["status"] == "completed"
    assert created["protected"] is True
    assert created["byte_size"] > 0
    assert len(created["archive_sha256"]) == 64
    counts = created["manifest_counts"]
    assert counts["documents"] >= 1
    assert counts["versions"] >= 1
    assert counts["chunks"] >= 1
    assert counts["keys_included"] == 0
    assert counts["files"] >= 2

    archive_path = backup_dir / created["relative_path"]
    archive_bytes = archive_path.read_bytes()
    assert text.encode("utf-8") not in archive_bytes
    assert b"backup-source.md" not in archive_bytes
    assert "备份来源原件".encode() not in archive_bytes
    assert store.key not in archive_bytes
    manifest, members = open_backup_archive(archive_bytes, store.key)
    assert manifest["format"] == "dushu-backup-v1"
    assert "metadata.sqlite3" in members
    assert "keys/metadata.key" not in members
    assert not any(name.startswith("keys/") for name in members)
    assert any(name.startswith("documents/") for name in members)
    assert text.encode("utf-8") in members["metadata.sqlite3"] or any(
        text.encode("utf-8") in data
        for name, data in members.items()
        if name.startswith("documents/")
    )

    verified = service.verify_backup(uid, created["backup_id"])
    assert verified["valid"] is True
    assert verified["counts"]["documents"] == counts["documents"]
    assert verified["member_count"] == len(members)

    # Tampering with any archive byte is detected and never reported as protected/valid.
    tampered = bytearray(archive_bytes)
    tampered[-1] ^= 0xFF
    archive_path.write_bytes(bytes(tampered))
    assert service.verify_backup(uid, created["backup_id"]) == {
        "backup_id": created["backup_id"],
        "valid": False,
        "error_category": "backup_invalid",
        "counts": counts,
    }
    assert document_id


def test_backup_retention_keeps_seven_daily_and_four_weekly_without_pruning_manual(
    store, owner, tmp_path
):
    uid = owner["user"].id
    backup_dir = tmp_path / "backups"
    service = BackupService(store, backup_dir=backup_dir)
    base = datetime(2026, 12, 1, 3, 0, 0, tzinfo=UTC).replace(tzinfo=None)
    for index in range(9):
        service.create_backup(uid, kind="daily", now=base + timedelta(days=index))
    for index in range(6):
        service.create_backup(uid, kind="weekly", now=base + timedelta(days=index, hours=1))
    manual = service.create_backup(uid, kind="manual", now=base + timedelta(days=20))

    daily = service.list_backups(uid, kind="daily")
    weekly = service.list_backups(uid, kind="weekly")
    assert len(daily) == 7
    assert len(weekly) == 4
    assert daily[0]["created_at"] > daily[-1]["created_at"]
    daily_files = list((backup_dir / "daily").glob("*.dushubackup"))
    weekly_files = list((backup_dir / "weekly").glob("*.dushubackup"))
    assert len(daily_files) == 7
    assert len(weekly_files) == 4
    assert (backup_dir / manual["relative_path"]).exists()
    assert service.get_backup(uid, manual["backup_id"])["kind"] == "manual"


def test_backup_failure_is_persisted_honestly_and_member_is_forbidden(store, owner, tmp_path):
    uid = owner["user"].id
    member = make_member(store, uid, "backup-member@dushu.test", "备份成员")
    broken_target = tmp_path / "not-a-directory"
    broken_target.write_text("file blocks directory creation", encoding="utf-8")
    service = BackupService(store, backup_dir=broken_target)

    with pytest.raises(BackupFailure):
        service.create_backup(uid, kind="manual")
    snapshots = service.list_backups(uid)
    assert len(snapshots) == 1
    assert snapshots[0]["status"] == "failed"
    assert snapshots[0]["error_category"] == "backup_write_failed"
    assert snapshots[0]["protected"] is False
    assert service.verify_backup(uid, snapshots[0]["backup_id"])["valid"] is False
    with pytest.raises(NotFoundError):
        service.get_backup(uid, "missing-backup")

    with pytest.raises(ForbiddenError):
        service.create_backup(member["user"].id, kind="manual")
    with pytest.raises(ForbiddenError):
        service.list_backups(member["user"].id)
    with pytest.raises(ForbiddenError):
        service.verify_backup(member["user"].id, snapshots[0]["backup_id"])

    # A fresh working service retries cleanly and reports protected only after real completion.
    working = BackupService(store, backup_dir=tmp_path / "backups")
    retried = working.create_backup(uid, kind="manual")
    assert retried["status"] == "completed"
    assert retried["protected"] is True
    assert working.verify_backup(uid, retried["backup_id"])["valid"] is True


def test_backup_dao_data_is_isolated_from_original_store(store, owner, tmp_path):
    # Ensure a backup snapshot can be opened independently of the live database file.
    uid = owner["user"].id
    backup_dir = tmp_path / "backups"
    service = BackupService(store, backup_dir=backup_dir)
    created = service.create_backup(uid, kind="manual")
    archive = (backup_dir / created["relative_path"]).read_bytes()
    restored_store = MetadataStore(data_dir=tmp_path / "restore-check")
    try:
        _, members = open_backup_archive(archive, store.key)
        restored_store.db_path.write_bytes(members["metadata.sqlite3"])
        assert restored_store.check_health() is True
        assert restored_store.schema_revision() == "0010_backup_snapshots"
    finally:
        restored_store.close()
