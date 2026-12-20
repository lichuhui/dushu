"""Versioned metadata migrations, proven on a disposable copy (Step 03, invariant 10)."""

from __future__ import annotations

import shutil

from sqlalchemy import inspect, text

from app import auth
from app.models import User
from app.storage import MetadataStore

EXPECTED_TABLES = {
    "users",
    "sessions",
    "spaces",
    "projects",
    "datasets",
    "acl_grants",
    "audit_events",
    "documents",
    "document_versions",
    "document_chunks",
    "import_jobs",
    "continuity_items",
    "answer_records",
    "answer_feedback",
    "memory_consents",
    "memory_sessions",
    "memory_session_messages",
    "memory_entries",
    "memory_save_previews",
    "learning_jobs",
    "invitations",
    "paired_devices",
    "task_drafts",
    "tasks",
    "task_events",
    "task_messages",
    "task_notifications",
    "notification_outbox",
    "ai_task_queue",
    "task_snapshots",
    "review_findings",
    "task_adoptions",
    "memory_corrections",
    "export_archives",
    "deletion_receipts",
    "backup_snapshots",
}


def test_fresh_store_is_at_head_and_contains_the_full_schema(store):
    assert store.schema_revision() == "0010_backup_snapshots"
    assert store.check_health() is True
    tables = set(inspect(store.engine).get_table_names())
    assert tables >= EXPECTED_TABLES
    assert store.db_path.is_file()
    assert store.key_path.is_file()


def test_upgrade_is_idempotent_and_downgrade_upgrade_roundtrips_on_a_copy(store):
    owner = auth.bootstrap_owner(
        store, email="owner@dushu.test", password="Owner-passphrase-2026!", display_name="所有者"
    )
    store_key_path = store.key_path
    source_db = store.db_path
    store.close()

    # Migrate a disposable copy, never the original.
    copy_db = source_db.parent / "copy" / "metadata-copy.db"
    copy_db.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_db, copy_db)
    copy_store = MetadataStore(db_path=copy_db, key_path=store_key_path)
    try:
        assert copy_store.schema_revision() == "0010_backup_snapshots"
        with copy_store.session() as db:
            assert db.get(User, owner.id) is not None
        # Running upgrade again is a no-op at head.
        copy_store.upgrade("head")
        assert copy_store.schema_revision() == "0010_backup_snapshots"

        copy_store.downgrade("base")
        copy_store.upgrade("head")
        assert copy_store.schema_revision() == "0010_backup_snapshots"
        tables = set(inspect(copy_store.engine).get_table_names())
        assert tables >= EXPECTED_TABLES
    finally:
        copy_store.close()


def test_downgrade_removes_the_schema_and_upgrade_recreates_it(tmp_path):
    disposable = MetadataStore(data_dir=tmp_path / "migration-sandbox")
    try:
        disposable.downgrade("base")
        with disposable.engine.connect() as connection:
            remaining = {
                row[0]
                for row in connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type='table'")
                ).all()
            }
        assert EXPECTED_TABLES.isdisjoint(remaining)
        assert disposable.schema_revision() is None
        disposable.upgrade("head")
        assert disposable.schema_revision() == "0010_backup_snapshots"
        assert set(inspect(disposable.engine).get_table_names()) >= EXPECTED_TABLES
    finally:
        disposable.close()
