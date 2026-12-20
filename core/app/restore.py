"""Isolated restore, deletion-ledger replay and consistency checks (Step 12b)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.backup import BackupService, BackupVerificationError, open_backup_archive
from app.deletion import DeletionService
from app.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.models import (
    BackupSnapshot,
    Document,
    DocumentChunk,
    DocumentVersion,
    MemoryEntry,
    User,
)
from app.storage import MetadataStore, record_audit

RESTORE_STATE_FILE = ".restore-state.json"
RPO_MAX_SECONDS = 24 * 60 * 60
RTO_MAX_SECONDS = 2 * 60 * 60


class RestoreIntegrityError(ConflictError):
    code = "restore_integrity_failed"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


class RestoreService:
    def __init__(
        self,
        store: MetadataStore,
        *,
        backup_dir: str | Path | None = None,
    ) -> None:
        self.store = store
        self.data_dir = Path(store.data_dir).resolve()
        self.backups = BackupService(store, backup_dir=backup_dir)
        self._backup_dir_override = Path(backup_dir) if backup_dir is not None else None

    def _require_owner(self, db: Any, actor_user_id: str) -> User:
        actor = db.get(User, actor_user_id)
        if actor is None or actor.disabled:
            raise ForbiddenError("unknown or disabled user")
        if not (actor.is_owner and actor.kind == "human"):
            raise ForbiddenError("only the workspace owner may restore a backup")
        return actor

    def _load_snapshot(self, actor_user_id: str, backup_id: str) -> tuple[dict[str, Any], bytes]:
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            row = db.get(BackupSnapshot, backup_id)
            if row is None:
                raise NotFoundError("backup snapshot not found")
            if row.status != "completed" or not row.relative_path or not row.archive_sha256:
                raise BackupVerificationError("backup snapshot is not completed")
            base = self.backups._backup_dir().resolve()
            target = (base / row.relative_path).resolve()
            if base not in target.parents or not target.exists():
                raise BackupVerificationError("backup archive file is missing")
            archive = target.read_bytes()
            if hashlib.sha256(archive).hexdigest() != row.archive_sha256:
                raise BackupVerificationError("backup archive checksum mismatch")
            return self.backups._snapshot_dict(row), archive

    def restore_backup(
        self,
        actor_user_id: str,
        backup_id: str,
        target_dir: str | Path,
    ) -> dict[str, Any]:
        """Restore into a new isolated directory and replay the deletion ledger."""

        target = Path(target_dir).resolve()
        if target == self.data_dir or self.data_dir in target.parents:
            raise ValidationError("restore target must be isolated from the live data directory")
        if target.exists() and any(target.iterdir()):
            raise ValidationError("restore target must be new or empty")
        snapshot, archive = self._load_snapshot(actor_user_id, backup_id)
        started = time.monotonic()
        created_at = snapshot.get("created_at")
        now = _now()
        rpo_seconds = 0.0
        if isinstance(created_at, str):
            rpo_seconds = max(0.0, (now - datetime.fromisoformat(created_at)).total_seconds())
        try:
            manifest, members = open_backup_archive(archive, self.store.key)
        except BackupVerificationError:
            raise
        if "metadata.sqlite3" not in members:
            raise RestoreIntegrityError("backup is missing the metadata database")
        manifest_counts = dict(manifest.get("counts", {}))
        created_target = not target.exists()
        target.mkdir(parents=True, exist_ok=True)
        restored_store: MetadataStore | None = None
        try:
            (target / "metadata.db").write_bytes(members["metadata.sqlite3"])
            for name, data in members.items():
                if name == "metadata.sqlite3":
                    continue
                relative = Path(name)
                if relative.is_absolute() or ".." in relative.parts:
                    raise RestoreIntegrityError("backup member path is unsafe")
                destination = (target / relative).resolve()
                if target not in destination.parents:
                    raise RestoreIntegrityError("backup member escapes restore target")
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(data)

            restored_store = MetadataStore(
                db_path=target / "metadata.db",
                key_path=self.store.key_path,
            )
            assert restored_store.check_health() is True
            with restored_store.session() as db:
                owner = db.scalar(select(User).where(User.is_owner.is_(True), User.kind == "human"))
                if owner is None:
                    raise RestoreIntegrityError("restored database has no workspace owner")
                restored_owner_id = owner.id

            # Deletion ledger replay happens before reporting member access ready.
            replay = DeletionService(restored_store).replay_ledger_on_restore(restored_owner_id)
            with restored_store.session() as db:
                actual = {
                    "documents": int(db.scalar(select(func.count()).select_from(Document)) or 0),
                    "versions": int(
                        db.scalar(select(func.count()).select_from(DocumentVersion)) or 0
                    ),
                    "chunks": int(db.scalar(select(func.count()).select_from(DocumentChunk)) or 0),
                    "memories": int(db.scalar(select(func.count()).select_from(MemoryEntry)) or 0),
                }
                expected = {
                    "documents": int(manifest_counts.get("documents", 0))
                    - int(replay.get("removed_documents", 0)),
                    "versions": int(manifest_counts.get("versions", 0))
                    - int(replay.get("removed_versions", 0)),
                    "chunks": int(manifest_counts.get("chunks", 0))
                    - int(replay.get("removed_chunks", 0)),
                    "memories": int(manifest_counts.get("memories", 0))
                    - int(replay.get("removed_memory_entries", 0)),
                }
                versions = list(db.scalars(select(DocumentVersion)))
                chunks = list(db.scalars(select(DocumentChunk)))
                doc_ids = set(db.scalars(select(Document.id)))
                version_ids = {version.id for version in versions}
                orphan_versions = sum(1 for v in versions if v.document_id not in doc_ids)
                orphan_chunks = sum(
                    1
                    for chunk in chunks
                    if chunk.document_id not in doc_ids or chunk.version_id not in version_ids
                )
                source_files_ok = 0
                source_files_bad = 0
                docs_root = (target / "documents").resolve()
                for version in versions:
                    path = (target / version.relative_path).resolve()
                    if docs_root not in path.parents or not path.is_file():
                        source_files_bad += 1
                        continue
                    if hashlib.sha256(path.read_bytes()).hexdigest() != version.content_hash:
                        source_files_bad += 1
                        continue
                    source_files_ok += 1
                index_consistent = orphan_chunks == 0 and orphan_versions == 0
                counts_match = actual == expected
                consistent = (
                    counts_match
                    and orphan_versions == 0
                    and orphan_chunks == 0
                    and source_files_bad == 0
                    and index_consistent
                )
                if not consistent:
                    raise RestoreIntegrityError(
                        "restored data failed count/source/index reconciliation"
                    )
                record_audit(
                    db,
                    actor_user_id=restored_owner_id,
                    action="restore.replayed",
                    target_type="backup",
                    target_id=backup_id,
                    detail={
                        "replayed_receipts": int(replay.get("replayed_receipts", 0)),
                        "removed_documents": int(replay.get("removed_documents", 0)),
                        "removed_files": int(replay.get("removed_files", 0)),
                        "removed_memory_entries": int(replay.get("removed_memory_entries", 0)),
                        "revoked_sessions": int(replay.get("revoked_sessions", 0)),
                        "backup_status": "restored",
                    },
                )
                rto_seconds = round(max(0.0, time.monotonic() - started), 3)
                rpo_seconds = round(rpo_seconds, 3)
                state = {
                    "format": "dushu-restore-v1",
                    "backup_id": backup_id,
                    "restored_at": _iso(now),
                    "manifest_counts": manifest_counts,
                    "restored_counts": actual,
                    "replay": replay,
                    "reconciliation": {
                        "counts_match": counts_match,
                        "source_files_ok": source_files_ok,
                        "source_files_bad": source_files_bad,
                        "orphan_versions": orphan_versions,
                        "orphan_chunks": orphan_chunks,
                        "index_consistent": index_consistent,
                        "consistent": consistent,
                    },
                    "rpo_seconds": rpo_seconds,
                    "rto_seconds": rto_seconds,
                    "rpo_within_24h": rpo_seconds <= RPO_MAX_SECONDS,
                    "rto_within_2h": rto_seconds <= RTO_MAX_SECONDS,
                    "members_access_ready": True,
                    "activated": False,
                }
            (target / RESTORE_STATE_FILE).write_text(
                json.dumps(state, ensure_ascii=False, sort_keys=True, indent=2),
                encoding="utf-8",
            )
            return {
                "backup_id": backup_id,
                "target_dir": str(target),
                "status": "restored",
                "manifest_counts": manifest_counts,
                "restored_counts": actual,
                "replay": replay,
                "reconciliation": state["reconciliation"],
                "rpo_seconds": rpo_seconds,
                "rto_seconds": rto_seconds,
                "rpo_within_24h": rpo_seconds <= RPO_MAX_SECONDS,
                "rto_within_2h": rto_seconds <= RTO_MAX_SECONDS,
                "members_access_ready": True,
                "activated": False,
                "source_backup": snapshot,
            }
        except Exception:
            if restored_store is not None:
                restored_store.close()
            if created_target and target.exists():
                shutil.rmtree(target, ignore_errors=True)
            else:
                for item in target.iterdir() if target.exists() else []:
                    if item.is_dir():
                        shutil.rmtree(item, ignore_errors=True)
                    else:
                        item.unlink(missing_ok=True)
            raise
        finally:
            if restored_store is not None:
                restored_store.close()

    def activate_restored(
        self,
        actor_user_id: str,
        restored_dir: str | Path,
        active_dir: str | Path,
    ) -> dict[str, Any]:
        """Atomically activate a fully reconciled staging directory.

        The previous active directory is moved aside as a rollback snapshot, never
        deleted. Both directories must be isolated from the live core store.
        """

        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
        staged = Path(restored_dir).resolve()
        active = Path(active_dir).resolve()
        if staged == self.data_dir or self.data_dir in staged.parents:
            raise ValidationError("restored directory must be isolated")
        if active == self.data_dir or self.data_dir in active.parents:
            raise ValidationError("active target must be isolated from the live data directory")
        state_path = staged / RESTORE_STATE_FILE
        if not state_path.is_file():
            raise ValidationError("restored directory has no restore state")
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state.get("format") != "dushu-restore-v1" or not state.get("members_access_ready"):
            raise RestoreIntegrityError("restore state is not ready for activation")
        if not state.get("reconciliation", {}).get("consistent"):
            raise RestoreIntegrityError("restore reconciliation did not pass")
        if active.exists() and any(active.iterdir()):
            previous = active.with_name(
                f"{active.name}.pre-restore-{_now().strftime('%Y%m%dT%H%M%S')}"
            )
            if previous.exists():
                raise ConflictError("previous restore snapshot name already exists")
            os.replace(active, previous)
            try:
                os.replace(staged, active)
            except Exception:
                os.replace(previous, active)
                raise
            state["activated"] = True
            state["previous_active_dir"] = str(previous)
        else:
            if active.exists():
                active.rmdir()
            os.replace(staged, active)
            state["activated"] = True
            state["previous_active_dir"] = None
        state_path = active / RESTORE_STATE_FILE
        state_path.write_text(
            json.dumps(state, ensure_ascii=False, sort_keys=True), encoding="utf-8"
        )
        return {
            "backup_id": state.get("backup_id"),
            "active_dir": str(active),
            "previous_active_dir": state.get("previous_active_dir"),
            "activated": True,
            "members_access_ready": True,
            "reconciliation": state.get("reconciliation", {}),
        }
