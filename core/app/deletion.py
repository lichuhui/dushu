"""Staged deletion receipts, minimal hash-only ledger and restore replay (Step 11b).

Logical deletion is deliberately distinct from physical erasure. Every stage is
persisted as it completes so a failed or interrupted run can be retried without
claiming success for unfinished work. The ledger row stores only an opaque id, the
deleted content hash, the deletion timestamp, status and per-stage result metadata;
it never stores document titles, filenames, text, paths or actor identifiers.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import inspect
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select, update

from app.documents import DocumentService
from app.errors import (
    ConflictError,
    DushuError,
    ForbiddenError,
    NotFoundError,
)
from app.models import (
    BackupSnapshot,
    DeletionReceipt,
    Document,
    DocumentChunk,
    DocumentVersion,
    ImportJob,
    MemoryEntry,
    Session,
    User,
    new_id,
)
from app.onboarding import load_space_config
from app.permissions import PermissionService
from app.storage import MetadataStore, record_audit

DELETE_STAGES: tuple[str, ...] = (
    "logical_delete",
    "cache_cleanup",
    "index_removal",
    "original_copy_deletion",
    "physical_compaction",
    "backup_rotation",
)


class BackupRotationUnavailable(ConflictError):
    code = "backup_rotation_unavailable"


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now(UTC).replace(tzinfo=None)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _initial_stages() -> list[dict[str, Any]]:
    return [
        {
            "stage": name,
            "status": "pending",
            "attempts": 0,
            "error_category": None,
            "result": {},
        }
        for name in DELETE_STAGES
    ]


def _is_canonical_uuid(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
    except (ValueError, AttributeError):
        return False
    return True


def _invoke_awaitable(value: Any) -> Any:
    if not inspect.isawaitable(value):
        return value
    box: dict[str, Any] = {}

    def runner() -> None:
        try:
            box["value"] = asyncio.run(value)
        except BaseException as exc:  # pragma: no cover - defensive bridge
            box["error"] = exc

    thread = threading.Thread(target=runner)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box.get("value")


class DeletionService:
    """Owner-only staged deletion with persisted receipts and restore replay."""

    def __init__(
        self,
        store: MetadataStore,
        *,
        adapter: Any | None = None,
        backup_dir: str | Path | None = None,
    ) -> None:
        self.store = store
        self.data_dir = Path(store.data_dir)
        self.documents = DocumentService(store)
        self.permissions = PermissionService(store)
        self.adapter = adapter
        if backup_dir is not None:
            self._backup_dir_override: Path | None = Path(backup_dir)
        else:
            self._backup_dir_override = None

    # ------------------------------------------------------------------ helpers
    def _backup_dir(self) -> Path:
        if self._backup_dir_override is not None:
            return self._backup_dir_override
        config = load_space_config(self.data_dir)
        if config is not None and config.backup_dir:
            return Path(config.backup_dir)
        return self.data_dir / "backups"

    def _require_owner(self, db: Any, actor_user_id: str) -> User:
        actor = db.get(User, actor_user_id)
        if actor is None or actor.disabled:
            raise ForbiddenError("unknown or disabled user")
        if not (actor.is_owner and actor.kind == "human"):
            raise ForbiddenError("only the workspace owner may delete data")
        return actor

    def _owner_id(self) -> str:
        with self.store.session() as db:
            owner = db.scalar(
                select(User)
                .where(User.is_owner.is_(True), User.kind == "human")
                .order_by(User.created_at.asc())
            )
            if owner is None:
                raise ForbiddenError("workspace owner is unavailable")
            return owner.id

    def _matching_document_ids(self, db: Any, content_hash: str) -> set[str]:
        direct = set(db.scalars(select(Document.id).where(Document.current_hash == content_hash)))
        versions = set(
            db.scalars(
                select(DocumentVersion.document_id).where(
                    DocumentVersion.content_hash == content_hash
                )
            )
        )
        return direct | versions

    def _receipt_dict(self, row: DeletionReceipt) -> dict[str, Any]:
        stages = copy.deepcopy(list(row.stages or []))
        by_name = {item.get("stage"): item for item in stages}
        logical_done = (by_name.get("logical_delete") or {}).get("status") == "completed"
        copy_done = (by_name.get("original_copy_deletion") or {}).get("status") == "completed"
        compaction_done = (by_name.get("physical_compaction") or {}).get("status") == "completed"
        all_stages_done = all(
            (by_name.get(name) or {}).get("status") in ("completed", "skipped")
            for name in DELETE_STAGES
        )
        physical_complete = copy_done and compaction_done and all_stages_done
        return {
            "id": row.id,
            "receipt_id": row.id,
            "content_hash": row.content_hash,
            "deleted_at": _iso(row.deleted_at),
            "status": row.status,
            "stages": stages,
            "logical_deletion_complete": logical_done,
            "physical_erasure_complete": physical_complete,
        }

    # ------------------------------------------------------------------ stages
    def _stage_logical_delete(self, content_hash: str, actor_user_id: str | None) -> dict[str, Any]:
        del actor_user_id
        with self.store.session() as db:
            ids = self._matching_document_ids(db, content_hash)
            changed = 0
            if ids:
                documents = list(db.scalars(select(Document).where(Document.id.in_(ids))))
                for document in documents:
                    if document.status != "deleted":
                        document.status = "deleted"
                        changed += 1
                db.flush()
            return {
                "matched_documents": len(ids),
                "logical_deleted_documents": changed,
            }

    def _stage_cache_cleanup(self, content_hash: str, actor_user_id: str | None) -> dict[str, Any]:
        del actor_user_id
        with self.store.session() as db:
            ids = self._matching_document_ids(db, content_hash)
            dataset_ids = set()
            if ids:
                dataset_ids = set(
                    db.scalars(select(Document.dataset_id).where(Document.id.in_(ids)))
                )
        for dataset_id in dataset_ids:
            self.permissions.cache.invalidate_dataset(dataset_id)
        return {"invalidated_datasets": len(dataset_ids)}

    def _adapter_forget(
        self,
        actor_user_id: str,
        dataset_id: str,
        data_id: str,
    ) -> None:
        if self.adapter is None:
            return
        result = self.adapter.forget(actor_user_id, dataset_id, data_id)
        _invoke_awaitable(result)

    def _stage_index_removal(self, content_hash: str, actor_user_id: str | None) -> dict[str, Any]:
        with self.store.session() as db:
            ids = self._matching_document_ids(db, content_hash)
            chunks: list[DocumentChunk] = []
            dataset_by_doc: dict[str, str] = {}
            if ids:
                docs = list(db.scalars(select(Document).where(Document.id.in_(ids))))
                dataset_by_doc = {doc.id: doc.dataset_id for doc in docs}
                chunks = list(
                    db.scalars(select(DocumentChunk).where(DocumentChunk.document_id.in_(ids)))
                )
            external_data = [
                (dataset_by_doc[chunk.document_id], chunk.cognee_data_id)
                for chunk in chunks
                if chunk.document_id in dataset_by_doc and _is_canonical_uuid(chunk.cognee_data_id)
            ]
            forgotten = 0
            if self.adapter is not None and external_data:
                actor = actor_user_id or self._owner_id()
                for dataset_id, data_id in external_data:
                    self._adapter_forget(actor, dataset_id, data_id)
                    forgotten += 1
            removed = 0
            if ids:
                result = db.execute(delete(DocumentChunk).where(DocumentChunk.document_id.in_(ids)))
                removed = int(result.rowcount or 0)
            if self.adapter is None:
                adapter_state = "not_configured"
            elif external_data:
                adapter_state = "forgotten"
            else:
                adapter_state = "no_external_data_ids"
            return {
                "removed_chunks": removed,
                "forgotten_data_ids": forgotten,
                "external_adapter": adapter_state,
            }

    def _stage_original_copy_deletion(
        self, content_hash: str, actor_user_id: str | None
    ) -> dict[str, Any]:
        del actor_user_id
        paths: list[Path] = []
        with self.store.session() as db:
            ids = self._matching_document_ids(db, content_hash)
            if ids:
                versions = list(
                    db.scalars(select(DocumentVersion).where(DocumentVersion.document_id.in_(ids)))
                )
                paths = [self.documents._version_path(version) for version in versions]
        deleted = 0
        missing = 0
        for path in paths:
            try:
                path.unlink()
                deleted += 1
            except FileNotFoundError:
                missing += 1
        return {"deleted_files": deleted, "already_missing": missing}

    def _stage_physical_compaction(
        self, content_hash: str, actor_user_id: str | None
    ) -> dict[str, Any]:
        del actor_user_id
        removed_documents = 0
        removed_versions = 0
        removed_chunks = 0
        removed_memory_entries = 0
        with self.store.session() as db:
            ids = self._matching_document_ids(db, content_hash)
            if ids:
                chunk_ids = list(
                    db.scalars(select(DocumentChunk.id).where(DocumentChunk.document_id.in_(ids)))
                )
                removed_chunks = len(chunk_ids)
                removed_versions = len(
                    list(
                        db.scalars(
                            select(DocumentVersion.id).where(DocumentVersion.document_id.in_(ids))
                        )
                    )
                )
                removed_documents = len(ids)
                memory_query = select(MemoryEntry).where(MemoryEntry.source_document_id.in_(ids))
                if chunk_ids:
                    memory_query = select(MemoryEntry).where(
                        (MemoryEntry.source_document_id.in_(ids))
                        | (MemoryEntry.source_chunk_id.in_(chunk_ids))
                    )
                memories = list(db.scalars(memory_query))
                removed_memory_entries = len(memories)
                for entry in memories:
                    db.delete(entry)
                db.flush()
                db.execute(delete(ImportJob).where(ImportJob.document_id.in_(ids)))
                db.execute(delete(DocumentChunk).where(DocumentChunk.document_id.in_(ids)))
                db.execute(delete(DocumentVersion).where(DocumentVersion.document_id.in_(ids)))
                db.execute(delete(Document).where(Document.id.in_(ids)))
            db.flush()
        with self.store.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.exec_driver_sql("VACUUM")
        return {
            "removed_documents": removed_documents,
            "removed_versions": removed_versions,
            "removed_chunks": removed_chunks,
            "removed_memory_entries": removed_memory_entries,
            "vacuumed": True,
        }

    def _stage_backup_rotation(
        self, content_hash: str, actor_user_id: str | None
    ) -> dict[str, Any]:
        del content_hash, actor_user_id
        backup_dir = self._backup_dir()
        files = (
            [path for path in backup_dir.rglob("*") if path.is_file()]
            if backup_dir.exists() and backup_dir.is_dir()
            else []
        )
        if not files:
            return {
                "backup_files_present": 0,
                "rotated_backups": 0,
                "detail": "no_backups_found",
            }
        base = backup_dir.resolve()
        relative_files = {
            path.resolve().relative_to(base).as_posix(): path.resolve() for path in files
        }
        with self.store.session() as db:
            rows = list(
                db.scalars(
                    select(BackupSnapshot).where(
                        BackupSnapshot.relative_path.in_(sorted(relative_files))
                    )
                )
            )
            managed = {row.relative_path for row in rows if row.relative_path in relative_files}
            unknown = sorted(set(relative_files) - managed)
            if unknown:
                raise BackupRotationUnavailable(
                    "backup files exist that are not managed by this workspace"
                )
            rotated = 0
            for row in rows:
                target = relative_files[str(row.relative_path)]
                if target.exists():
                    target.unlink()
                db.delete(row)
                rotated += 1
        return {
            "backup_files_present": len(files),
            "rotated_backups": rotated,
            "detail": "managed_backups_rotated",
        }

    def _run_stage(
        self, stage: str, content_hash: str, actor_user_id: str | None
    ) -> dict[str, Any]:
        handlers = {
            "logical_delete": self._stage_logical_delete,
            "cache_cleanup": self._stage_cache_cleanup,
            "index_removal": self._stage_index_removal,
            "original_copy_deletion": self._stage_original_copy_deletion,
            "physical_compaction": self._stage_physical_compaction,
            "backup_rotation": self._stage_backup_rotation,
        }
        return handlers[stage](content_hash, actor_user_id)

    # ------------------------------------------------------------------ public API
    def request_delete(
        self,
        actor_user_id: str,
        document_id: str,
        *,
        process: bool = True,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        moment = _now(now)
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            document = db.get(Document, document_id)
            if document is None:
                raise NotFoundError("document not found")
            content_hash = document.current_hash
            existing = db.scalar(
                select(DeletionReceipt)
                .where(DeletionReceipt.content_hash == content_hash)
                .order_by(DeletionReceipt.deleted_at.desc())
            )
            if document.status == "deleted" and existing is not None:
                receipt_id = existing.id
            else:
                receipt_id = new_id()
                db.add(
                    DeletionReceipt(
                        id=receipt_id,
                        content_hash=content_hash,
                        deleted_at=moment,
                        status="pending",
                        stages=_initial_stages(),
                    )
                )
                db.flush()
                record_audit(
                    db,
                    actor_user_id=actor_user_id,
                    action="deletion.requested",
                    target_type="deletion_receipt",
                    target_id=receipt_id,
                    detail={
                        "receipt_id": receipt_id,
                        "stage": "requested",
                        "stage_status": "pending",
                        "physical_erasure_complete": False,
                    },
                )
        if not process:
            return self.get_receipt(actor_user_id, receipt_id)
        return self.process_receipt(receipt_id, actor_user_id=actor_user_id)

    def process_receipt(
        self,
        receipt_id: str,
        *,
        actor_user_id: str | None = None,
        max_stages: int | None = None,
    ) -> dict[str, Any]:
        with self.store.session() as db:
            row = db.get(DeletionReceipt, receipt_id)
            if row is None:
                raise NotFoundError("deletion receipt not found")
            content_hash = row.content_hash
            if row.status == "completed":
                return self._receipt_dict(row)
            row.status = "in_progress"
            stages = copy.deepcopy(list(row.stages or _initial_stages()))
            db.flush()
        executed = 0
        for stage_entry in stages:
            name = str(stage_entry.get("stage"))
            if stage_entry.get("status") in ("completed", "skipped"):
                continue
            if max_stages is not None and executed >= max_stages:
                break
            executed += 1
            stage_entry["attempts"] = int(stage_entry.get("attempts") or 0) + 1
            failure: DushuError | None = None
            failed = False
            result: dict[str, Any] = {}
            try:
                result = self._run_stage(name, content_hash, actor_user_id)
                stage_entry["status"] = "completed"
                stage_entry["error_category"] = None
                stage_entry["result"] = result
            except Exception as exc:
                failed = True
                failure = exc if isinstance(exc, DushuError) else None
                stage_entry["status"] = "failed"
                stage_entry["error_category"] = (
                    exc.code if failure is not None else "stage_exception"
                )
                stage_entry["result"] = {}
            all_done = all(item.get("status") in ("completed", "skipped") for item in stages)
            with self.store.session() as db:
                row = db.get(DeletionReceipt, receipt_id)
                if row is None:
                    raise NotFoundError("deletion receipt not found")
                row.stages = copy.deepcopy(stages)
                if failed:
                    row.status = "incomplete"
                elif all_done:
                    row.status = "completed"
                else:
                    row.status = "in_progress"
                record_audit(
                    db,
                    actor_user_id=actor_user_id,
                    action="deletion.stage_failed" if failed else "deletion.stage_completed",
                    target_type="deletion_receipt",
                    target_id=receipt_id,
                    outcome="failed" if failed else "ok",
                    detail={
                        "receipt_id": receipt_id,
                        "stage": name,
                        "stage_status": stage_entry["status"],
                        "attempts": stage_entry["attempts"],
                        "error_category": stage_entry.get("error_category"),
                        "removed_documents": (
                            result.get("removed_documents")
                            if name == "physical_compaction"
                            else None
                        ),
                        "removed_files": (
                            result.get("deleted_files")
                            if name == "original_copy_deletion"
                            else None
                        ),
                        "removed_memory_entries": (
                            result.get("removed_memory_entries")
                            if name == "physical_compaction"
                            else None
                        ),
                        "vacuumed": (
                            result.get("vacuumed") if name == "physical_compaction" else None
                        ),
                    },
                )
                db.flush()
                payload = self._receipt_dict(row)
            if failed:
                return payload
        with self.store.session() as db:
            row = db.get(DeletionReceipt, receipt_id)
            if row is None:
                raise NotFoundError("deletion receipt not found")
            if row.status == "completed":
                record_audit(
                    db,
                    actor_user_id=actor_user_id,
                    action="deletion.completed",
                    target_type="deletion_receipt",
                    target_id=receipt_id,
                    detail={
                        "receipt_id": receipt_id,
                        "stage": "completed",
                        "stage_status": "completed",
                        "physical_erasure_complete": True,
                    },
                )
            return self._receipt_dict(row)

    def list_receipts(self, actor_user_id: str) -> list[dict[str, Any]]:
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            rows = db.scalars(select(DeletionReceipt).order_by(DeletionReceipt.deleted_at.desc()))
            return [self._receipt_dict(row) for row in rows]

    def get_receipt(self, actor_user_id: str, receipt_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            row = db.get(DeletionReceipt, receipt_id)
            if row is None:
                raise NotFoundError("deletion receipt not found")
            return self._receipt_dict(row)

    def retry_receipt(self, actor_user_id: str, receipt_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
        return self.process_receipt(receipt_id, actor_user_id=actor_user_id)

    def recover_incomplete(self) -> list[dict[str, Any]]:
        with self.store.session() as db:
            ids = list(
                db.scalars(select(DeletionReceipt.id).where(DeletionReceipt.status != "completed"))
            )
        results: list[dict[str, Any]] = []
        for receipt_id in ids:
            results.append(self.process_receipt(receipt_id))
        return results

    def replay_ledger_on_restore(self, actor_user_id: str) -> dict[str, Any]:
        """Replay every deletion receipt before restored member access is reopened."""

        removed_documents = 0
        removed_files = 0
        removed_memory_entries = 0
        removed_chunks = 0
        removed_versions = 0
        dataset_ids: set[str] = set()
        revoked_sessions = 0
        invalidated_users = 0
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            receipts = list(db.scalars(select(DeletionReceipt)))
            hashes = {row.content_hash for row in receipts if row.content_hash}
            all_document_ids: set[str] = set()
            for content_hash in hashes:
                all_document_ids |= self._matching_document_ids(db, content_hash)
            version_rows: list[DocumentVersion] = []
            if all_document_ids:
                documents = list(
                    db.scalars(select(Document).where(Document.id.in_(all_document_ids)))
                )
                dataset_ids = {doc.dataset_id for doc in documents}
                version_rows = list(
                    db.scalars(
                        select(DocumentVersion).where(
                            DocumentVersion.document_id.in_(all_document_ids)
                        )
                    )
                )
                chunk_ids = list(
                    db.scalars(
                        select(DocumentChunk.id).where(
                            DocumentChunk.document_id.in_(all_document_ids)
                        )
                    )
                )
                removed_documents = len(documents)
                removed_versions = len(version_rows)
                removed_chunks = len(chunk_ids)
                removed_files = self._unlink_versions(version_rows)
                memory_query = select(MemoryEntry).where(
                    MemoryEntry.source_document_id.in_(all_document_ids)
                )
                if chunk_ids:
                    memory_query = select(MemoryEntry).where(
                        (MemoryEntry.source_document_id.in_(all_document_ids))
                        | (MemoryEntry.source_chunk_id.in_(chunk_ids))
                    )
                memories = list(db.scalars(memory_query))
                removed_memory_entries = len(memories)
                for entry in memories:
                    db.delete(entry)
                db.execute(delete(ImportJob).where(ImportJob.document_id.in_(all_document_ids)))
                db.execute(
                    delete(DocumentChunk).where(DocumentChunk.document_id.in_(all_document_ids))
                )
                db.execute(
                    delete(DocumentVersion).where(DocumentVersion.document_id.in_(all_document_ids))
                )
                db.execute(delete(Document).where(Document.id.in_(all_document_ids)))
            if hashes:
                removed_files += self._sweep_orphan_files(hashes)
            members = list(db.scalars(select(User).where(User.is_owner.is_(False))))
            for member in members:
                member.permission_version = int(member.permission_version or 0) + 1
                invalidated_users += 1
            member_ids = [member.id for member in members]
            if member_ids:
                result = db.execute(
                    update(Session)
                    .where(Session.user_id.in_(member_ids), Session.revoked_at.is_(None))
                    .values(revoked_at=_now())
                )
                revoked_sessions = int(result.rowcount or 0)
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="deletion.ledger_replayed",
                target_type="deletion_receipt",
                outcome="ok",
                detail={
                    "replayed_receipts": len(receipts),
                    "removed_documents": removed_documents,
                    "removed_files": removed_files,
                    "removed_memory_entries": removed_memory_entries,
                    "revoked_sessions": revoked_sessions,
                    "invalidated_users": invalidated_users,
                },
            )
            db.flush()
        for dataset_id in dataset_ids:
            self.permissions.cache.invalidate_dataset(dataset_id)
        for member in members:
            self.permissions.cache.invalidate_user(member.id)
        return {
            "replayed_receipts": len(receipts),
            "removed_documents": removed_documents,
            "removed_versions": removed_versions,
            "removed_chunks": removed_chunks,
            "removed_files": removed_files,
            "removed_memory_entries": removed_memory_entries,
            "revoked_sessions": revoked_sessions,
            "invalidated_datasets": len(dataset_ids),
            "invalidated_users": invalidated_users,
            "members_access_ready": True,
        }

    def _unlink_versions(self, versions: list[DocumentVersion]) -> int:
        deleted = 0
        for version in versions:
            path = self.documents._version_path(version)
            try:
                path.unlink()
                deleted += 1
            except FileNotFoundError:
                continue
        return deleted

    def _sweep_orphan_files(self, hashes: set[str]) -> int:
        root = self.documents._records_root()
        if not root.exists():
            return 0
        deleted = 0
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            try:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                continue
            if digest in hashes:
                try:
                    path.unlink()
                    deleted += 1
                except OSError:
                    continue
        return deleted


__all__ = ["DELETE_STAGES", "BackupRotationUnavailable", "DeletionService"]
