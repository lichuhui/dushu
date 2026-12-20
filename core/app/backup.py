"""Encrypted consistent backup snapshots and retention (Step 12a).

Snapshots bundle a SQLite online-backup copy of the metadata database (including
the deletion ledger), immutable originals, configuration and optional Cognee
files into one archive encrypted with a key derived from the separately
protected metadata master key. The raw key is never stored inside the archive.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sqlite3
import tempfile
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import func, select

from app.backup_maintenance import MaintenanceGate
from app.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.models import (
    BackupSnapshot,
    DeletionReceipt,
    Document,
    DocumentChunk,
    DocumentVersion,
    MemoryEntry,
    User,
    new_id,
)
from app.onboarding import config_path, load_space_config
from app.storage import MetadataStore, record_audit

BACKUP_MAGIC = b"DUSHUBK1\n"
BACKUP_AAD = b"dushu-backup-encrypted-v1"
BACKUP_FORMAT = "dushu-backup-v1"
DEFAULT_DAILY_RETENTION = 7
DEFAULT_WEEKLY_RETENTION = 4
BACKUP_KINDS = ("daily", "weekly", "manual")
SCHEDULE_FILE = "backup-schedule.json"
DEFAULT_SCHEDULE = {
    "enabled": False,
    "daily_time_utc": "03:00",
    "weekly_day": 6,
    "paused": False,
}


class BackupFailure(ConflictError):
    code = "backup_failed"


class BackupVerificationError(ConflictError):
    code = "backup_invalid"


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now(UTC).replace(tzinfo=None)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _derive_key(master_key: bytes) -> bytes:
    return hashlib.sha256(master_key + b":dushu-backup-v1").digest()


def encrypt_backup_archive(zip_bytes: bytes, master_key: bytes) -> bytes:
    nonce = os.urandom(12)
    ciphertext = AESGCM(_derive_key(master_key)).encrypt(nonce, zip_bytes, BACKUP_AAD)
    return BACKUP_MAGIC + nonce + ciphertext


def decrypt_backup_archive(archive_bytes: bytes, master_key: bytes) -> bytes:
    if not archive_bytes.startswith(BACKUP_MAGIC):
        raise BackupVerificationError("backup archive header is invalid")
    body = archive_bytes[len(BACKUP_MAGIC) :]
    if len(body) < 12 + 16:
        raise BackupVerificationError("backup archive is truncated")
    nonce, ciphertext = body[:12], body[12:]
    try:
        return AESGCM(_derive_key(master_key)).decrypt(nonce, ciphertext, BACKUP_AAD)
    except Exception as exc:
        raise BackupVerificationError("backup archive cannot be decrypted or was tampered") from exc


def open_backup_archive(
    archive_bytes: bytes, master_key: bytes
) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Decrypt and integrity-check an archive; returns (manifest, member bytes)."""

    zip_bytes = decrypt_backup_archive(archive_bytes, master_key)
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as bundle:
            names = set(bundle.namelist())
            if "manifest.json" not in names:
                raise BackupVerificationError("backup manifest is missing")
            manifest = json.loads(bundle.read("manifest.json").decode("utf-8"))
            if manifest.get("format") != BACKUP_FORMAT:
                raise BackupVerificationError("backup format is unsupported")
            members: dict[str, bytes] = {}
            for entry in manifest.get("files", []):
                path = str(entry.get("path", ""))
                if not path or path.startswith("/") or ".." in Path(path).parts:
                    raise BackupVerificationError("backup manifest path is unsafe")
                if path not in names:
                    raise BackupVerificationError(f"backup member is missing: {path}")
                data = bundle.read(path)
                if hashlib.sha256(data).hexdigest() != entry.get("sha256"):
                    raise BackupVerificationError(f"backup member checksum mismatch: {path}")
                members[path] = data
            return manifest, members
    except BackupVerificationError:
        raise
    except Exception as exc:
        raise BackupVerificationError("backup archive is corrupt") from exc


class BackupService:
    def __init__(
        self,
        store: MetadataStore,
        *,
        backup_dir: str | Path | None = None,
        data_dir: str | Path | None = None,
    ) -> None:
        self.store = store
        self.data_dir = Path(data_dir or store.data_dir)
        self._backup_dir_override = Path(backup_dir) if backup_dir is not None else None
        self.daily_retention = DEFAULT_DAILY_RETENTION
        self.weekly_retention = DEFAULT_WEEKLY_RETENTION

    def _backup_dir(self) -> Path:
        if self._backup_dir_override is not None:
            return self._backup_dir_override
        config = load_space_config(self.store.data_dir)
        if config is not None and config.backup_dir:
            return Path(config.backup_dir)
        return self.store.data_dir / "backups"

    def _require_owner(self, db: Any, actor_user_id: str) -> User:
        actor = db.get(User, actor_user_id)
        if actor is None or actor.disabled:
            raise ForbiddenError("unknown or disabled user")
        if not (actor.is_owner and actor.kind == "human"):
            raise ForbiddenError("only the workspace owner may manage backups")
        return actor

    @staticmethod
    def _snapshot_dict(row: BackupSnapshot) -> dict[str, Any]:
        return {
            "id": row.id,
            "backup_id": row.id,
            "kind": row.kind,
            "status": row.status,
            "filename": row.filename,
            "relative_path": row.relative_path,
            "archive_sha256": row.archive_sha256,
            "byte_size": row.byte_size,
            "manifest_counts": dict(row.manifest_counts or {}),
            "error_category": row.error_category,
            "created_by_user_id": row.created_by_user_id,
            "created_at": _iso(row.created_at),
            "completed_at": _iso(row.completed_at),
            "protected": row.status == "completed",
        }

    # --------------------------------------------------------------- creation
    def _sqlite_snapshot_bytes(self) -> bytes:
        with tempfile.TemporaryDirectory(prefix="dushu-backup-") as tmp:
            dest_path = Path(tmp) / "metadata.sqlite3"
            source = sqlite3.connect(str(self.store.db_path))
            dest = sqlite3.connect(str(dest_path))
            try:
                source.backup(dest)
            finally:
                dest.close()
                source.close()
            return dest_path.read_bytes()

    def _collect_counts(self, db: Any) -> dict[str, int]:
        return {
            "documents": int(db.scalar(select(func.count()).select_from(Document)) or 0),
            "versions": int(db.scalar(select(func.count()).select_from(DocumentVersion)) or 0),
            "chunks": int(db.scalar(select(func.count()).select_from(DocumentChunk)) or 0),
            "memories": int(db.scalar(select(func.count()).select_from(MemoryEntry)) or 0),
            "deletion_receipts": int(
                db.scalar(select(func.count()).select_from(DeletionReceipt)) or 0
            ),
        }

    def _build_archive(self, kind: str, created_at: datetime) -> tuple[bytes, dict[str, int]]:
        with self.store.session() as db:
            counts = self._collect_counts(db)
        files: dict[str, bytes] = {"metadata.sqlite3": self._sqlite_snapshot_bytes()}
        documents_dir = self.data_dir / "documents"
        if documents_dir.exists():
            for path in sorted(documents_dir.rglob("*")):
                if path.is_file():
                    relative = path.relative_to(self.data_dir).as_posix()
                    files[relative] = path.read_bytes()
        cfg = config_path(self.store.data_dir)
        if cfg.exists():
            files["space-config.json"] = cfg.read_bytes()
        cognee_dir = self.data_dir / "cognee"
        if cognee_dir.exists():
            for path in sorted(cognee_dir.rglob("*")):
                if path.is_file():
                    relative = path.relative_to(self.data_dir).as_posix()
                    files[relative] = path.read_bytes()
        entries = [
            {
                "path": name,
                "sha256": hashlib.sha256(data).hexdigest(),
                "size": len(data),
            }
            for name, data in sorted(files.items())
        ]
        counts = {**counts, "files": len(files), "keys_included": 0}
        manifest = {
            "format": BACKUP_FORMAT,
            "kind": kind,
            "created_at": _iso(created_at),
            "counts": counts,
            "includes": [
                "metadata",
                "originals",
                "configuration",
                "deletion_ledger",
                "cognee_files",
            ],
            "excludes": ["keys", "exports"],
            "files": entries,
        }
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
            for name, data in sorted(files.items()):
                bundle.writestr(name, data)
            bundle.writestr(
                "manifest.json",
                json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8"),
            )
        archive = encrypt_backup_archive(buffer.getvalue(), self.store.key)
        return archive, counts

    def _atomic_write(self, path: Path, payload: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".backup-", dir=str(path.parent))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def _prune(self, db: Any) -> list[str]:
        pruned: list[str] = []
        limits = {"daily": self.daily_retention, "weekly": self.weekly_retention}
        for kind, keep in limits.items():
            rows = list(
                db.scalars(
                    select(BackupSnapshot)
                    .where(BackupSnapshot.kind == kind, BackupSnapshot.status == "completed")
                    .order_by(BackupSnapshot.created_at.desc(), BackupSnapshot.id.desc())
                )
            )
            for row in rows[keep:]:
                if row.relative_path:
                    target = (self._backup_dir() / row.relative_path).resolve()
                    base = self._backup_dir().resolve()
                    if base in target.parents and target.exists():
                        target.unlink()
                db.delete(row)
                pruned.append(row.relative_path or row.id)
        return pruned

    def create_backup(
        self,
        actor_user_id: str,
        *,
        kind: str = "manual",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if kind not in BACKUP_KINDS:
            raise ValidationError("backup kind must be daily, weekly or manual")
        created_at = _now(now)
        backup_id = new_id()
        filename = (
            f"backup-{kind}-{created_at.strftime('%Y%m%dT%H%M%S')}-{backup_id[:8]}.dushubackup"
        )
        relative = f"{kind}/{filename}"
        gate = MaintenanceGate(self.store.data_dir)
        gate.acquire(reason=f"backup:{kind}", backup_id=backup_id)
        try:
            with self.store.session() as db:
                self._require_owner(db, actor_user_id)
                row = BackupSnapshot(
                    id=backup_id,
                    kind=kind,
                    status="running",
                    filename=filename,
                    relative_path=relative,
                    byte_size=0,
                    manifest_counts={},
                    created_by_user_id=actor_user_id,
                    created_at=created_at,
                )
                db.add(row)
                record_audit(
                    db,
                    actor_user_id=actor_user_id,
                    action="backup.started",
                    target_type="backup",
                    target_id=backup_id,
                    detail={"backup_kind": kind, "backup_status": "running"},
                )
            try:
                archive, counts = self._build_archive(kind, created_at)
                archive_sha = hashlib.sha256(archive).hexdigest()
                target = self._backup_dir() / relative
                self._atomic_write(target, archive)
            except Exception as exc:
                category = exc.code if hasattr(exc, "code") else "backup_write_failed"
                with self.store.session() as db:
                    row = db.get(BackupSnapshot, backup_id)
                    if row is not None:
                        row.status = "failed"
                        row.error_category = str(category)
                    record_audit(
                        db,
                        actor_user_id=actor_user_id,
                        action="backup.failed",
                        target_type="backup",
                        target_id=backup_id,
                        outcome="failure",
                        detail={
                            "backup_kind": kind,
                            "backup_status": "failed",
                            "error_category": "backup_write_failed",
                        },
                    )
                raise BackupFailure("backup snapshot could not be created") from exc

            with self.store.session() as db:
                row = db.get(BackupSnapshot, backup_id)
                if row is None:
                    raise NotFoundError("backup snapshot disappeared during write")
                row.status = "completed"
                row.archive_sha256 = archive_sha
                row.byte_size = len(archive)
                row.manifest_counts = counts
                row.completed_at = _now(now)
                pruned = self._prune(db)
                record_audit(
                    db,
                    actor_user_id=actor_user_id,
                    action="backup.completed",
                    target_type="backup",
                    target_id=backup_id,
                    detail={
                        "backup_kind": kind,
                        "backup_status": "completed",
                        "archive_sha256": archive_sha,
                        "byte_size": len(archive),
                        "pruned_backups": len(pruned),
                    },
                )
                return self._snapshot_dict(row)
        finally:
            gate.release()

    # --------------------------------------------------------------- schedule
    def _schedule_path(self) -> Path:
        return Path(self.store.data_dir) / SCHEDULE_FILE

    def _load_schedule(self) -> dict[str, Any]:
        schedule = dict(DEFAULT_SCHEDULE)
        path = self._schedule_path()
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    schedule.update(
                        {
                            "enabled": bool(raw.get("enabled", False)),
                            "paused": bool(raw.get("paused", False)),
                            "daily_time_utc": str(raw.get("daily_time_utc") or "03:00"),
                            "weekly_day": int(raw.get("weekly_day", 6)),
                        }
                    )
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                return dict(DEFAULT_SCHEDULE)
        return schedule

    def _save_schedule(self, schedule: dict[str, Any]) -> None:
        path = self._schedule_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".backup-schedule-", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(schedule, handle, ensure_ascii=False, sort_keys=True)
            os.replace(temp_name, path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def schedule_status(self, actor_user_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            latest_daily = db.scalar(
                select(BackupSnapshot)
                .where(BackupSnapshot.kind == "daily", BackupSnapshot.status == "completed")
                .order_by(BackupSnapshot.created_at.desc())
                .limit(1)
            )
            latest_weekly = db.scalar(
                select(BackupSnapshot)
                .where(BackupSnapshot.kind == "weekly", BackupSnapshot.status == "completed")
                .order_by(BackupSnapshot.created_at.desc())
                .limit(1)
            )
            latest_failure = db.scalar(
                select(BackupSnapshot)
                .where(BackupSnapshot.status == "failed")
                .order_by(BackupSnapshot.created_at.desc())
                .limit(1)
            )
            return {
                **self._load_schedule(),
                "maintenance": MaintenanceGate(self.store.data_dir).current(),
                "latest_daily": self._snapshot_dict(latest_daily) if latest_daily else None,
                "latest_weekly": self._snapshot_dict(latest_weekly) if latest_weekly else None,
                "latest_failure": self._snapshot_dict(latest_failure) if latest_failure else None,
                "alert": (
                    "最近一次备份失败, 当前没有新增已保护快照; 请检查备份目录并重试"
                    if latest_failure is not None
                    and (
                        latest_daily is None
                        or latest_failure.created_at > latest_daily.created_at
                    )
                    and (
                        latest_weekly is None
                        or latest_failure.created_at > latest_weekly.created_at
                    )
                    else None
                ),
            }

    def update_schedule(
        self,
        actor_user_id: str,
        *,
        enabled: bool | None = None,
        paused: bool | None = None,
        daily_time_utc: str | None = None,
        weekly_day: int | None = None,
    ) -> dict[str, Any]:
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
        schedule = self._load_schedule()
        if enabled is not None:
            schedule["enabled"] = bool(enabled)
        if paused is not None:
            schedule["paused"] = bool(paused)
        if daily_time_utc is not None:
            value = daily_time_utc.strip()
            try:
                hour_text, minute_text = value.split(":", 1)
                hour, minute = int(hour_text), int(minute_text)
            except (ValueError, AttributeError) as exc:
                raise ValidationError("daily_time_utc 必须为 HH:MM") from exc
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValidationError("daily_time_utc 必须为 HH:MM")
            schedule["daily_time_utc"] = f"{hour:02d}:{minute:02d}"
        if weekly_day is not None:
            if not 0 <= int(weekly_day) <= 6:
                raise ValidationError("weekly_day 必须为 0-6")
            schedule["weekly_day"] = int(weekly_day)
        self._save_schedule(schedule)
        with self.store.session() as db:
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="backup.schedule.update",
                target_type="backup_schedule",
                outcome="ok",
                detail={"kind": "backup_schedule", "status": "updated"},
            )
        return self.schedule_status(actor_user_id)

    def _completed_on(self, db: Any, kind: str, moment: datetime) -> bool:
        start = datetime.combine(moment.date(), datetime.min.time())
        end = start + timedelta(days=1)
        row = db.scalar(
            select(BackupSnapshot.id).where(
                BackupSnapshot.kind == kind,
                BackupSnapshot.status == "completed",
                BackupSnapshot.created_at >= start,
                BackupSnapshot.created_at < end,
            )
        )
        return row is not None

    def run_scheduled_backup(
        self, actor_user_id: str, *, now: datetime | None = None
    ) -> dict[str, Any]:
        schedule = self._load_schedule()
        if not schedule.get("enabled"):
            return {"skipped": True, "reason": "disabled"}
        if schedule.get("paused"):
            return {"skipped": True, "reason": "paused"}
        moment = _now(now)
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            weekly_due = (
                moment.weekday() == int(schedule["weekly_day"])
                and not self._completed_on(db, "weekly", moment)
            )
            daily_due = not self._completed_on(db, "daily", moment)
        if weekly_due:
            kind = "weekly"
        elif daily_due:
            kind = "daily"
        else:
            return {"skipped": True, "reason": "already_completed_today"}
        snapshot = self.create_backup(actor_user_id, kind=kind, now=moment)
        return {
            "skipped": False,
            "kind": kind,
            "maintenance_window": "low-write task pause ended",
            "backup": snapshot,
        }

    # ------------------------------------------------------------- inspection
    def list_backups(self, actor_user_id: str, *, kind: str | None = None) -> list[dict[str, Any]]:
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            statement = select(BackupSnapshot).order_by(BackupSnapshot.created_at.desc())
            if kind is not None:
                statement = statement.where(BackupSnapshot.kind == kind)
            return [self._snapshot_dict(row) for row in db.scalars(statement)]

    def get_backup(self, actor_user_id: str, backup_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            row = db.get(BackupSnapshot, backup_id)
            if row is None:
                raise NotFoundError("backup snapshot not found")
            return self._snapshot_dict(row)

    def verify_backup(self, actor_user_id: str, backup_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            row = db.get(BackupSnapshot, backup_id)
            if row is None:
                raise NotFoundError("backup snapshot not found")
            snapshot = self._snapshot_dict(row)
            if row.status != "completed" or not row.relative_path:
                return {
                    "backup_id": backup_id,
                    "valid": False,
                    "error_category": "backup_not_completed",
                    "counts": snapshot["manifest_counts"],
                }
            base = self._backup_dir().resolve()
            target = (self._backup_dir() / row.relative_path).resolve()
            if base not in target.parents or not target.exists():
                return {
                    "backup_id": backup_id,
                    "valid": False,
                    "error_category": "backup_file_missing",
                    "counts": snapshot["manifest_counts"],
                }
            data = target.read_bytes()
            try:
                if hashlib.sha256(data).hexdigest() != row.archive_sha256:
                    raise BackupVerificationError("archive checksum mismatch")
                manifest, members = open_backup_archive(data, self.store.key)
            except BackupVerificationError:
                return {
                    "backup_id": backup_id,
                    "valid": False,
                    "error_category": "backup_invalid",
                    "counts": snapshot["manifest_counts"],
                }
            return {
                "backup_id": backup_id,
                "valid": True,
                "format": manifest.get("format"),
                "counts": manifest.get("counts", {}),
                "member_count": len(members),
                "archive_sha256": row.archive_sha256,
            }
