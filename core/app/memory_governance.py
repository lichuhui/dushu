"""Memory correction and encrypted project export (Step 11a).

Corrections never mutate graph nodes in place: they create a new version of the
authoritative memory note document (or a new correction note for non-note sources),
rebuild its local derived chunks, supersede the old memory entry and keep explicit
correction provenance. Encrypted exports are owner-only, authenticated, and derive a
per-export encryption key from an explicit passphrase with a random salt; the export
key is therefore handled separately from the metadata master key.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select

from app.documents import DocumentService, document_dict, version_dict
from app.errors import (
    ConflictError,
    DecryptionError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.importers import reject_prohibited_secrets
from app.memory import MemoryService
from app.models import (
    Dataset,
    Document,
    DocumentChunk,
    DocumentVersion,
    ExportArchive,
    MemoryCorrection,
    MemoryEntry,
    Project,
    User,
    new_id,
)
from app.onboarding import load_space_config
from app.permissions import PermissionService
from app.storage import MetadataStore, record_audit

EXPORT_FORMAT = "dushu-export-v1"
EXPORT_ARCHIVE_FORMAT = "dushu-export-encrypted-v1"
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
MIN_PASSPHRASE_LENGTH = 8


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now(UTC).replace(tzinfo=None)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(value: str) -> bytes:
    try:
        return base64.b64decode(value, validate=True)
    except Exception as exc:
        raise DecryptionError("export archive encoding is invalid") from exc


def _derive_key(passphrase: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        passphrase.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=32,
        maxmem=64 * 1024 * 1024,
    )


def decrypt_archive(archive_bytes: bytes, passphrase: str) -> dict[str, Any]:
    """Authenticate and decrypt an export archive, returning the plaintext envelope."""

    if not passphrase:
        raise DecryptionError("export passphrase is required")
    try:
        header = json.loads(archive_bytes.decode("utf-8"))
    except Exception as exc:
        raise DecryptionError("export archive header is invalid") from exc
    if not isinstance(header, dict) or header.get("format") != EXPORT_ARCHIVE_FORMAT:
        raise DecryptionError("unrecognized export archive format")
    try:
        kdf = header["kdf"]
        if kdf.get("name") != "scrypt":
            raise DecryptionError("unsupported export key derivation")
        salt = _unb64(kdf["salt"])
        nonce = _unb64(header["nonce"])
        ciphertext = _unb64(header["ciphertext"])
        content_hash = str(header["content_sha256"])
        key = _derive_key(
            passphrase,
            salt,
            int(kdf["n"]),
            int(kdf["r"]),
            int(kdf["p"]),
        )
        aad = f"{EXPORT_FORMAT}:{content_hash}".encode("ascii")
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, aad)
    except DecryptionError:
        raise
    except (InvalidTag, KeyError, TypeError, ValueError) as exc:
        raise DecryptionError(
            "export archive could not be decrypted or failed its integrity check"
        ) from exc
    if hashlib.sha256(plaintext).hexdigest() != content_hash:
        raise DecryptionError("export archive content hash does not match")
    try:
        envelope = json.loads(plaintext.decode("utf-8"))
    except Exception as exc:
        raise DecryptionError("export archive payload is not valid JSON") from exc
    if not isinstance(envelope, dict) or envelope.get("format") != EXPORT_FORMAT:
        raise DecryptionError("export archive payload format is invalid")
    return envelope


class MemoryCorrectionService:
    """Correct an authoritative memory fact with tracked history and derived rebuild."""

    def __init__(self, store: MetadataStore) -> None:
        self.store = store
        self.permissions = PermissionService(store)
        self.documents = DocumentService(store)
        self.memory = MemoryService(store)

    def _actor(self, actor_user_id: str) -> User:
        with self.store.session() as db:
            actor = db.get(User, actor_user_id)
            if actor is None or actor.disabled:
                raise ForbiddenError("unknown or disabled user")
            return actor

    def _correction_dict(self, row: MemoryCorrection) -> dict[str, Any]:
        return {
            "id": row.id,
            "project_id": row.project_id,
            "dataset_id": row.dataset_id,
            "previous_entry_id": row.previous_entry_id,
            "corrected_entry_id": row.corrected_entry_id,
            "corrected_by_user_id": row.corrected_by_user_id,
            "reason": row.reason,
            "source_document_id": row.source_document_id,
            "source_version": row.source_version,
            "created_at": _iso(row.created_at),
        }

    def correct_entry(
        self,
        actor_user_id: str,
        entry_id: str,
        *,
        new_text: str,
        reason: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        moment = _now(now)
        cleaned = (new_text or "").strip()
        if not cleaned:
            raise ValidationError("corrected memory text is required")
        reject_prohibited_secrets(cleaned)
        if reason:
            reject_prohibited_secrets(reason)
        actor = self._actor(actor_user_id)
        with self.store.session() as db:
            entry = db.get(MemoryEntry, entry_id)
            if entry is None:
                raise NotFoundError("memory entry not found")
            dataset = db.get(Dataset, entry.dataset_id)
            project = db.get(Project, entry.project_id)
            if dataset is None or project is None:
                raise NotFoundError("memory destination is unavailable")
            allowed = (
                bool(actor.is_owner)
                or entry.user_id == actor.id
                or project.owner_user_id == actor.id
                or dataset.owner_user_id == actor.id
            )
            if not allowed:
                raise ForbiddenError("not authorized to correct this memory entry")
            if entry.status != "current":
                raise ConflictError("only a current memory entry can be corrected")
            if cleaned == (entry.text or "").strip():
                raise ValidationError("corrected memory text is unchanged")
            previous = self.memory._entry_dict(entry)
            old_text = entry.text
            del old_text
            source_document_id = entry.source_document_id
            dataset_id = entry.dataset_id
            project_id = entry.project_id
            owner_user_id = entry.user_id
            kind = entry.kind
            fact_key = entry.fact_key
            old_entry_id = entry.id
            data_class = dataset.data_class if hasattr(dataset, "data_class") else "L2"
            source_doc = db.get(Document, source_document_id) if source_document_id else None
            can_update_note = bool(
                source_doc is not None
                and source_doc.dataset_id == dataset_id
                and source_doc.status != "deleted"
                and source_doc.title.startswith("Memory")
            )
            note_document_id = source_doc.id if can_update_note else None
            note_base_hash = source_doc.current_hash if can_update_note else None
            note_filename = source_doc.original_filename if can_update_note else None
            note_media_type = source_doc.media_type if can_update_note else None
            note_data_class = source_doc.data_class if can_update_note else data_class
        self.permissions.authorize(actor_user_id, dataset_id, "write")
        if note_document_id and note_base_hash:
            submission = self.documents.update_document(
                actor_user_id,
                note_document_id,
                base_hash=note_base_hash,
                filename=note_filename or f"memory-{old_entry_id[:8]}.txt",
                media_type=note_media_type or "text/note",
                text=cleaned,
                data_class=note_data_class,
            )
            target_document_id = note_document_id
        else:
            submission = self.documents.import_document(
                actor_user_id,
                dataset_id,
                filename=f"memory-correction-{old_entry_id[:8]}-{new_id()[:8]}.txt",
                media_type="text/note",
                text=cleaned,
                title=f"Memory correction: {cleaned[:40]}",
                data_class=note_data_class,
            )
            target_document_id = submission.document["id"]
        job = submission.job
        if job.get("stage") == "queued":
            job_stage = self.documents.process_job(job["id"])
            if job_stage != "ready":
                raise ConflictError("rebuilt memory note did not become ready")
        detail = self.documents.get_document(actor_user_id, target_document_id)
        version_number = int(submission.version.get("version") or 1)
        version_row = next(
            (item for item in detail.get("versions", []) if item.get("version") == version_number),
            None,
        )
        if version_row is None:
            raise ConflictError("rebuilt memory note version is missing")
        chunks = version_row.get("chunks") or []
        if not chunks:
            raise ConflictError("rebuilt memory note has no derived chunks")
        chunk_id = chunks[0]["id"]
        with self.store.session() as db:
            old_entry = db.get(MemoryEntry, old_entry_id)
            if old_entry is None:
                raise NotFoundError("memory entry not found")
            if old_entry.status != "current":
                raise ConflictError("memory entry changed during correction; reload and retry")
            new_entry_id = new_id()
            correction_id = new_id()
            old_entry.status = "superseded"
            old_entry.superseded_by_id = new_entry_id
            old_entry.updated_at = moment
            new_entry = MemoryEntry(
                id=new_entry_id,
                user_id=owner_user_id,
                project_id=project_id,
                dataset_id=dataset_id,
                kind=kind,
                text=cleaned,
                status="current",
                fact_key=fact_key,
                supersedes_id=old_entry_id,
                superseded_by_id=None,
                conflict_with_ids=[],
                origin="correction",
                source_document_id=target_document_id,
                source_chunk_id=chunk_id,
                source_version=version_number,
                source_learning_job_id=None,
                confirmed_by=actor_user_id,
                created_at=moment,
                updated_at=moment,
            )
            correction = MemoryCorrection(
                id=correction_id,
                project_id=project_id,
                dataset_id=dataset_id,
                previous_entry_id=old_entry_id,
                corrected_entry_id=new_entry_id,
                corrected_by_user_id=actor_user_id,
                reason=reason.strip() if reason and reason.strip() else None,
                source_document_id=target_document_id,
                source_version=version_number,
                created_at=moment,
            )
            db.add(new_entry)
            db.flush()
            db.add(correction)
            db.flush()
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="memory_entry.corrected",
                target_type="memory_entry",
                target_id=new_entry_id,
                detail={
                    "dataset_id": dataset_id,
                    "correction_id": correction_id,
                    "previous_entry_id": old_entry_id,
                    "corrected_entry_id": new_entry_id,
                    "document_id": target_document_id,
                    "version": version_number,
                    "kind": kind,
                    "origin": "correction",
                    "status": "current",
                    "entry_count": 1,
                },
            )
            payload = self.memory._entry_dict(new_entry)
            correction_payload = self._correction_dict(correction)
            previous_entry_payload = {
                **previous,
                "status": old_entry.status,
                "superseded_by_id": old_entry.superseded_by_id,
            }
        return {
            "entry": payload,
            "previous_entry": previous_entry_payload,
            "correction": correction_payload,
            "document_id": target_document_id,
            "version": version_number,
            "chunk_id": chunk_id,
            "rebuilt": True,
        }

    def list_corrections(
        self, actor_user_id: str, *, project_id: str | None = None
    ) -> list[dict[str, Any]]:
        self._actor(actor_user_id)
        with self.store.session() as db:
            query = select(MemoryCorrection).order_by(MemoryCorrection.created_at.desc())
            if project_id:
                query = query.where(MemoryCorrection.project_id == project_id)
            rows = list(db.scalars(query))
            result: list[dict[str, Any]] = []
            for row in rows:
                previous = db.get(MemoryEntry, row.previous_entry_id)
                if previous is None:
                    continue
                if not self.memory._can_read_entry(db, actor_user_id, previous):
                    continue
                result.append(self._correction_dict(row))
            return result


class EncryptedExportService:
    """Owner-only encrypted whole-archive export of a project."""

    def __init__(self, store: MetadataStore) -> None:
        self.store = store
        self.data_dir = Path(store.data_dir)
        self.documents = DocumentService(store)

    def _exports_root(self) -> Path:
        return self.data_dir / "exports"

    def _archive_path(self, relative_path: str) -> Path:
        root = self._exports_root().resolve()
        target = (self.data_dir / relative_path).resolve()
        if root not in target.parents and target != root:
            raise ValidationError("export archive path escapes the controlled store")
        return target

    def _require_owner(self, db: Any, actor_user_id: str) -> User:
        actor = db.get(User, actor_user_id)
        if actor is None or actor.disabled:
            raise ForbiddenError("unknown or disabled user")
        if not (actor.is_owner and actor.kind == "human"):
            raise ForbiddenError("only the workspace owner may export or inspect archives")
        return actor

    def _export_dict(self, row: ExportArchive) -> dict[str, Any]:
        return {
            "id": row.id,
            "export_id": row.id,
            "project_id": row.project_id,
            "requested_by_user_id": row.requested_by_user_id,
            "filename": row.filename,
            "relative_path": row.relative_path,
            "format_version": row.format_version,
            "algorithm": row.algorithm,
            "kdf": row.kdf,
            "content_sha256": row.content_sha256,
            "archive_sha256": row.archive_sha256,
            "byte_size": row.byte_size,
            "manifest_counts": dict(row.manifest_counts or {}),
            "created_at": _iso(row.created_at),
        }

    def _validate_passphrase(self, passphrase: str) -> str:
        if not isinstance(passphrase, str) or len(passphrase) < MIN_PASSPHRASE_LENGTH:
            raise ValidationError(
                f"export passphrase must be at least {MIN_PASSPHRASE_LENGTH} characters"
            )
        return passphrase

    def export_project(
        self,
        actor_user_id: str,
        project_id: str,
        *,
        passphrase: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        moment = _now(now)
        self._validate_passphrase(passphrase)
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            project = db.get(Project, project_id)
            if project is None:
                raise NotFoundError("project not found")
            datasets = list(
                db.scalars(
                    select(Dataset)
                    .where(Dataset.project_id == project_id)
                    .order_by(Dataset.created_at.asc())
                )
            )
            dataset_ids = [item.id for item in datasets]
            documents = (
                list(
                    db.scalars(
                        select(Document)
                        .where(Document.dataset_id.in_(dataset_ids))
                        .order_by(Document.created_at.asc())
                    )
                )
                if dataset_ids
                else []
            )
            documents = [item for item in documents if item.status != "deleted"]
            document_ids = [item.id for item in documents]
            versions = (
                list(
                    db.scalars(
                        select(DocumentVersion)
                        .where(DocumentVersion.document_id.in_(document_ids))
                        .order_by(DocumentVersion.version.asc())
                    )
                )
                if document_ids
                else []
            )
            chunks = (
                list(
                    db.scalars(
                        select(DocumentChunk)
                        .where(DocumentChunk.document_id.in_(document_ids))
                        .order_by(DocumentChunk.version.asc(), DocumentChunk.chunk_index.asc())
                    )
                )
                if document_ids
                else []
            )
            memories = list(
                db.scalars(
                    select(MemoryEntry)
                    .where(MemoryEntry.project_id == project_id)
                    .order_by(MemoryEntry.created_at.asc())
                )
            )
            version_rows = {item.id: item for item in versions}
            originals: list[dict[str, Any]] = []
            source_mappings: list[dict[str, Any]] = []
            for document in documents:
                doc_versions: list[dict[str, Any]] = []
                for version in versions:
                    if version.document_id != document.id:
                        continue
                    raw = self.documents._verify_original(version)
                    doc_versions.append(
                        {
                            **version_dict(version),
                            "content_base64": _b64(raw),
                        }
                    )
                originals.append(
                    {
                        **document_dict(document),
                        "versions": doc_versions,
                    }
                )
            for chunk in chunks:
                version = version_rows.get(chunk.version_id)
                if version is None:
                    continue
                source_mappings.append(
                    {
                        "document_id": chunk.document_id,
                        "version_id": chunk.version_id,
                        "version": chunk.version,
                        "chunk_id": chunk.id,
                        "chunk_index": chunk.chunk_index,
                        "start_offset": chunk.start_offset,
                        "end_offset": chunk.end_offset,
                        "page_start": chunk.page_start,
                        "page_end": chunk.page_end,
                        "text_hash": chunk.text_hash,
                        "cognee_data_id": chunk.cognee_data_id,
                        "content_hash": version.content_hash,
                    }
                )
            memory_payload = [self._memory_dict(db, entry, datasets) for entry in memories]
            config = load_space_config(self.data_dir)
            configuration = config.to_dict() if config is not None else {"configured": False}
            project_payload = {
                "id": project.id,
                "name": project.name,
                "owner_user_id": project.owner_user_id,
            }
            project_name = project.name
            del project_name
        counts = {
            "datasets": len(datasets),
            "documents": len(originals),
            "versions": sum(len(item["versions"]) for item in originals),
            "memories": len(memory_payload),
            "source_mappings": len(source_mappings),
        }
        envelope = {
            "format": EXPORT_FORMAT,
            "created_at": _iso(moment),
            "project": project_payload,
            "configuration": configuration,
            "originals": originals,
            "memories": memory_payload,
            "source_mappings": source_mappings,
            "manifest": {
                "format_version": EXPORT_FORMAT,
                "counts": counts,
                "includes": [
                    "originals",
                    "memories",
                    "source_mappings",
                    "configuration",
                ],
            },
        }
        plaintext = json.dumps(
            envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        content_hash = hashlib.sha256(plaintext).hexdigest()
        export_id = new_id()
        salt = os.urandom(16)
        nonce = os.urandom(12)
        key = _derive_key(passphrase, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
        aad = f"{EXPORT_FORMAT}:{content_hash}".encode("ascii")
        ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad)
        header = {
            "format": EXPORT_ARCHIVE_FORMAT,
            "archive_id": export_id,
            "created_at": _iso(moment),
            "algorithm": "AES-256-GCM",
            "kdf": {
                "name": "scrypt",
                "salt": _b64(salt),
                "n": SCRYPT_N,
                "r": SCRYPT_R,
                "p": SCRYPT_P,
                "dklen": 32,
            },
            "nonce": _b64(nonce),
            "ciphertext": _b64(ciphertext),
            "content_sha256": content_hash,
        }
        archive_bytes = json.dumps(
            header, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        archive_sha256 = hashlib.sha256(archive_bytes).hexdigest()
        relative_path = f"exports/export-{export_id}.dushuenc"
        target = self._archive_path(relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".export-", dir=str(target.parent))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(archive_bytes)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, target)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        filename = f"dushu-export-{project_id[:8]}-{export_id[:8]}.dushuenc"
        with self.store.session() as db:
            row = ExportArchive(
                id=export_id,
                project_id=project_id,
                requested_by_user_id=actor_user_id,
                filename=filename,
                relative_path=relative_path,
                format_version=EXPORT_FORMAT,
                algorithm="AES-256-GCM",
                kdf="scrypt",
                content_sha256=content_hash,
                archive_sha256=archive_sha256,
                byte_size=len(archive_bytes),
                manifest_counts=counts,
                created_at=moment,
            )
            db.add(row)
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="export.created",
                target_type="export_archive",
                target_id=export_id,
                detail={
                    "export_id": export_id,
                    "format_version": EXPORT_FORMAT,
                    "document_count": counts["documents"],
                    "memory_count": counts["memories"],
                    "archive_sha256": archive_sha256,
                    "byte_size": len(archive_bytes),
                    "status": "completed",
                },
            )
            db.flush()
            payload = self._export_dict(row)
        return payload

    def _memory_dict(self, db: Any, entry: MemoryEntry, datasets: list[Dataset]) -> dict[str, Any]:
        dataset_name = next(
            (item.display_name for item in datasets if item.id == entry.dataset_id), None
        )
        return {
            "id": entry.id,
            "user_id": entry.user_id,
            "project_id": entry.project_id,
            "dataset_id": entry.dataset_id,
            "dataset_name": dataset_name,
            "kind": entry.kind,
            "text": entry.text,
            "status": entry.status,
            "fact_key": entry.fact_key,
            "supersedes_id": entry.supersedes_id,
            "superseded_by_id": entry.superseded_by_id,
            "conflict_with_ids": list(entry.conflict_with_ids or []),
            "origin": entry.origin,
            "source_document_id": entry.source_document_id,
            "source_chunk_id": entry.source_chunk_id,
            "source_version": entry.source_version,
            "source_learning_job_id": entry.source_learning_job_id,
            "confirmed_by": entry.confirmed_by,
            "created_at": _iso(entry.created_at),
            "updated_at": _iso(entry.updated_at),
        }

    def list_exports(
        self, actor_user_id: str, *, project_id: str | None = None
    ) -> list[dict[str, Any]]:
        with self.store.session() as db:
            self._require_owner(db, actor_user_id)
            query = select(ExportArchive).order_by(ExportArchive.created_at.desc())
            if project_id:
                query = query.where(ExportArchive.project_id == project_id)
            return [self._export_dict(row) for row in db.scalars(query)]

    def _export_row(self, db: Any, actor_user_id: str, export_id: str) -> ExportArchive:
        self._require_owner(db, actor_user_id)
        row = db.get(ExportArchive, export_id)
        if row is None:
            raise NotFoundError("export archive not found")
        return row

    def download_export(self, actor_user_id: str, export_id: str) -> tuple[dict[str, Any], bytes]:
        with self.store.session() as db:
            row = self._export_row(db, actor_user_id, export_id)
            payload = self._export_dict(row)
            relative_path = row.relative_path
            expected = row.archive_sha256
        target = self._archive_path(relative_path)
        if not target.is_file():
            raise NotFoundError("export archive file is missing")
        archive_bytes = target.read_bytes()
        if hashlib.sha256(archive_bytes).hexdigest() != expected:
            raise DecryptionError("export archive file failed its integrity check")
        return payload, archive_bytes

    def open_export(self, actor_user_id: str, export_id: str, *, passphrase: str) -> dict[str, Any]:
        _payload, archive_bytes = self.download_export(actor_user_id, export_id)
        return decrypt_archive(archive_bytes, passphrase)

    def verify_export(
        self, actor_user_id: str, export_id: str, *, passphrase: str
    ) -> dict[str, Any]:
        payload, archive_bytes = self.download_export(actor_user_id, export_id)
        envelope = decrypt_archive(archive_bytes, passphrase)
        counts = {
            "datasets": len({item.get("dataset_id") for item in envelope.get("originals", [])}),
            "documents": len(envelope.get("originals", [])),
            "versions": sum(
                len(item.get("versions", [])) for item in envelope.get("originals", [])
            ),
            "memories": len(envelope.get("memories", [])),
            "source_mappings": len(envelope.get("source_mappings", [])),
        }
        return {
            "export_id": export_id,
            "valid": True,
            "format": envelope.get("format"),
            "content_sha256": payload["content_sha256"],
            "manifest": envelope.get("manifest", {}),
            "verified_counts": counts,
        }


# Public helper kept out of the classes so tests and Step 12 restore tooling can inspect
# archive confidentiality without constructing a store.
__all__ = [
    "EXPORT_ARCHIVE_FORMAT",
    "EXPORT_FORMAT",
    "EncryptedExportService",
    "MemoryCorrectionService",
    "decrypt_archive",
]
