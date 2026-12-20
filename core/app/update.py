"""Signed update verification, migration rehearsal and combined rollback (Step 12c)."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from app.backup import BackupService, open_backup_archive
from app.errors import ConflictError, ForbiddenError, ValidationError
from app.models import BackupSnapshot, User
from app.storage import MetadataStore

UPDATE_FORMAT = "dushu-update-v1"
REQUIRED_PINS = ("app", "cognee", "embedding", "config")


def configured_update_public_key() -> bytes | None:
    raw = os.environ.get("DUSHU_UPDATE_PUBLIC_KEY", "").strip()
    if not raw:
        return None
    try:
        decoded = base64.b64decode(raw, validate=True)
    except Exception as exc:
        raise ValidationError("DUSHU_UPDATE_PUBLIC_KEY 不是有效的 Base64 公钥") from exc
    if len(decoded) != 32:
        raise ValidationError("DUSHU_UPDATE_PUBLIC_KEY 必须是 32 字节 Ed25519 公钥")
    return decoded


def configured_update_pins() -> dict[str, str] | None:
    raw = os.environ.get("DUSHU_UPDATE_PINS", "").strip()
    if not raw:
        return None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValidationError("DUSHU_UPDATE_PINS 不是有效的 JSON") from exc
    if not isinstance(payload, dict) or any(
        not isinstance(payload.get(key), str) or not payload.get(key) for key in REQUIRED_PINS
    ):
        raise ValidationError("DUSHU_UPDATE_PINS 必须包含 app、cognee、embedding、config 版本锁")
    return {key: str(payload[key]) for key in REQUIRED_PINS}


class UpdateVerificationError(ConflictError):
    code = "update_verification_failed"


class UpdateRehearsalFailed(ConflictError):
    code = "update_rehearsal_failed"


class UpdateFailedRolledBack(ConflictError):
    code = "update_failed_rolled_back"

    def __init__(self, message: str, result: dict[str, Any]) -> None:
        super().__init__(message)
        self.result = result


def canonical_manifest_bytes(manifest: dict[str, Any]) -> bytes:
    payload = {key: value for key, value in manifest.items() if key != "signature"}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


class UpdateService:
    def __init__(
        self,
        store: MetadataStore,
        *,
        backup_dir: str | Path | None = None,
    ) -> None:
        self.store = store
        self.backup_dir = Path(backup_dir) if backup_dir is not None else None
        self.backups = BackupService(store, backup_dir=backup_dir)

    def _require_owner(self, actor_user_id: str) -> User:
        with self.store.session() as db:
            actor = db.get(User, actor_user_id)
            if actor is None or actor.disabled:
                raise ForbiddenError("unknown or disabled user")
            if not (actor.is_owner and actor.kind == "human"):
                raise ForbiddenError("only the workspace owner may apply updates")
            return actor

    def verify_update(
        self,
        actor_user_id: str,
        bundle_dir: str | Path,
        *,
        public_key: bytes,
        pinned_versions: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        self._require_owner(actor_user_id)
        bundle = Path(bundle_dir).resolve()
        manifest_path = bundle / "manifest.json"
        if not manifest_path.is_file():
            raise UpdateVerificationError("update manifest is missing")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise UpdateVerificationError("update manifest is malformed") from exc
        if manifest.get("format") != UPDATE_FORMAT:
            raise UpdateVerificationError("unsupported update format")
        for key in ("version", "release_id", "pinned_versions", "files", "signature"):
            if key not in manifest:
                raise UpdateVerificationError(f"update manifest is missing {key}")
        pins = manifest.get("pinned_versions")
        if not isinstance(pins, dict) or any(not pins.get(key) for key in REQUIRED_PINS):
            raise UpdateVerificationError(
                "update pins must cover app, cognee, embedding and config"
            )
        if pinned_versions is not None:
            for key, expected in pinned_versions.items():
                if pins.get(key) != expected:
                    raise UpdateVerificationError(f"update pin mismatch for {key}")
        try:
            signature = base64.b64decode(str(manifest["signature"]), validate=True)
        except Exception as exc:
            raise UpdateVerificationError("update signature encoding is invalid") from exc
        try:
            Ed25519PublicKey.from_public_bytes(public_key).verify(
                signature, canonical_manifest_bytes(manifest)
            )
        except (InvalidSignature, ValueError) as exc:
            raise UpdateVerificationError("update signature is invalid") from exc

        files = manifest.get("files")
        if not isinstance(files, dict) or not files:
            raise UpdateVerificationError("update payload file list is empty")
        verified_files: dict[str, str] = {}
        for raw_name, expected_hash in files.items():
            name = str(raw_name)
            relative = Path(name)
            if (
                relative.is_absolute()
                or relative.drive
                or relative.root
                or ".." in relative.parts
                or not expected_hash
            ):
                raise UpdateVerificationError("update payload path is unsafe")
            source = (bundle / "files" / relative).resolve()
            payload_root = (bundle / "files").resolve()
            if payload_root not in source.parents or not source.is_file():
                raise UpdateVerificationError(f"update payload is missing: {name}")
            actual = hashlib.sha256(source.read_bytes()).hexdigest()
            if actual != expected_hash:
                raise UpdateVerificationError(f"update payload checksum mismatch: {name}")
            verified_files[name] = actual
        return {
            "verified": True,
            "version": manifest["version"],
            "release_id": manifest["release_id"],
            "pinned_versions": dict(pins),
            "target_revision": manifest.get("target_revision"),
            "files": verified_files,
            "manifest": manifest,
        }

    def rehearse_migration(
        self,
        actor_user_id: str,
        target_revision: str | None,
        *,
        rehearsal_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        self._require_owner(actor_user_id)
        current_revision = self.store.schema_revision()
        if target_revision is None:
            return {
                "ok": True,
                "current_revision": current_revision,
                "target_revision": current_revision,
                "rehearsal_revision": current_revision,
                "rehearsed": False,
            }
        if rehearsal_dir is not None:
            root = Path(rehearsal_dir).resolve()
            if root == Path(self.store.data_dir).resolve():
                raise ValidationError("migration rehearsal must use an isolated directory")
            if root.exists() and any(root.iterdir()):
                raise ValidationError("migration rehearsal directory must be new or empty")
            temporary = None
            work = root
            work.mkdir(parents=True, exist_ok=True)
        else:
            temporary = tempfile.TemporaryDirectory(prefix="dushu-migration-rehearsal-")
            work = Path(temporary.name)
        copy_db = work / "rehearsal.db"
        copy_store: MetadataStore | None = None
        try:
            shutil.copy2(self.store.db_path, copy_db)
            copy_store = MetadataStore(db_path=copy_db, key_path=self.store.key_path)
            try:
                copy_store.upgrade(target_revision)
            except Exception as exc:
                raise UpdateRehearsalFailed(
                    f"migration rehearsal failed for target {target_revision}"
                ) from exc
            rehearsal_revision = copy_store.schema_revision()
            if rehearsal_revision != target_revision:
                raise UpdateRehearsalFailed("migration rehearsal ended at an unexpected revision")
            return {
                "ok": True,
                "current_revision": current_revision,
                "target_revision": target_revision,
                "rehearsal_revision": rehearsal_revision,
                "rehearsed": True,
            }
        finally:
            if copy_store is not None:
                copy_store.close()
            if temporary is not None:
                temporary.cleanup()

    def apply_update(
        self,
        actor_user_id: str,
        bundle_dir: str | Path,
        *,
        public_key: bytes,
        active_app_dir: str | Path,
        pinned_versions: dict[str, str] | None = None,
        target_revision: str | None = None,
        after_swap_hook: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        verified = self.verify_update(
            actor_user_id, bundle_dir, public_key=public_key, pinned_versions=pinned_versions
        )
        manifest = verified["manifest"]
        revision = (
            target_revision if target_revision is not None else manifest.get("target_revision")
        )
        rehearsal = self.rehearse_migration(actor_user_id, revision)
        backup = self.backups.create_backup(actor_user_id, kind="manual")
        active = Path(active_app_dir).resolve()
        if not active.is_dir():
            raise ValidationError("active application directory does not exist")
        staged = active.with_name(active.name + ".update-staging")
        previous = active.with_name(active.name + ".pre-update-rollback")
        if staged.exists() or previous.exists():
            raise ConflictError("leftover update staging or rollback directory exists")
        shutil.copytree(active, staged)
        payload_root = (Path(bundle_dir).resolve() / "files").resolve()
        for raw_name in verified["files"]:
            relative = Path(raw_name)
            destination = (staged / relative).resolve()
            if staged.resolve() not in destination.parents:
                shutil.rmtree(staged, ignore_errors=True)
                raise UpdateVerificationError("update payload path escapes staged application")
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(payload_root / relative, destination)

        migration_attempted = False
        swapped = False
        try:
            if revision is not None:
                migration_attempted = True
                self.store.upgrade(revision)
            os.replace(active, previous)
            swapped = True
            os.replace(staged, active)
            if after_swap_hook is not None:
                after_swap_hook()
        except Exception as exc:
            rolled_back = False
            if swapped:
                failed = active.with_name(active.name + ".failed-update")
                if failed.exists():
                    shutil.rmtree(failed, ignore_errors=True)
                if active.exists():
                    os.replace(active, failed)
                os.replace(previous, active)
                shutil.rmtree(failed, ignore_errors=True)
                rolled_back = True
            if staged.exists():
                shutil.rmtree(staged, ignore_errors=True)
            if migration_attempted:
                self._restore_storage_from_backup(actor_user_id, backup)
            result = {
                "applied": False,
                "rolled_back": rolled_back or migration_attempted,
                "version": manifest["version"],
                "backup_id": backup["backup_id"],
                "storage_restored": migration_attempted,
                "error": str(exc),
            }
            raise UpdateFailedRolledBack("update failed and was rolled back", result) from exc
        return {
            "applied": True,
            "verified": True,
            "version": manifest["version"],
            "release_id": manifest["release_id"],
            "backup_id": backup["backup_id"],
            "previous_app_dir": str(previous),
            "target_revision": revision,
            "rehearsal": rehearsal,
        }

    def _restore_storage_from_backup(
        self, actor_user_id: str, backup: dict[str, Any]
    ) -> dict[str, Any]:
        backup_dir = self.backups._backup_dir()
        archive = (backup_dir / backup["relative_path"]).resolve()
        if backup_dir.resolve() not in archive.parents or not archive.is_file():
            raise UpdateVerificationError("pre-update backup archive is unavailable")
        _, members = open_backup_archive(archive.read_bytes(), self.store.key)
        if "metadata.sqlite3" not in members:
            raise UpdateVerificationError("pre-update backup lacks metadata database")
        self.store.replace_database_bytes(members["metadata.sqlite3"])
        with self.store.session() as db:
            owner = db.get(User, actor_user_id)
            if owner is None or not owner.is_owner:
                raise UpdateVerificationError("rollback database failed owner verification")
            row = db.get(BackupSnapshot, backup["backup_id"])
            if row is None:
                db.add(
                    BackupSnapshot(
                        id=backup["backup_id"],
                        kind=backup["kind"],
                        status="completed",
                        filename=backup["filename"],
                        relative_path=backup["relative_path"],
                        archive_sha256=backup["archive_sha256"],
                        byte_size=int(backup["byte_size"]),
                        manifest_counts=dict(backup["manifest_counts"]),
                        created_by_user_id=backup["created_by_user_id"],
                        created_at=datetime.fromisoformat(backup["created_at"]),
                        completed_at=datetime.now(UTC).replace(tzinfo=None),
                    )
                )
            else:
                row.status = "completed"
                row.filename = backup["filename"]
                row.relative_path = backup["relative_path"]
                row.archive_sha256 = backup["archive_sha256"]
                row.byte_size = int(backup["byte_size"])
                row.manifest_counts = dict(backup["manifest_counts"])
                row.completed_at = datetime.now(UTC).replace(tzinfo=None)
        return {"restored": True, "backup_id": backup["backup_id"]}
