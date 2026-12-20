"""Durable document import, immutable versions, source mapping and serial import jobs (Step 05)."""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import shutil
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select

from app.errors import (
    ConflictError,
    DocumentTooLargeError,
    ForbiddenError,
    JobTerminalError,
    NotFoundError,
    SecretDetectedError,
    SourceIntegrityError,
    StaleBaseHashError,
    UnsupportedFormatError,
    ValidationError,
)
from app.importers import chunk_text, extract_document, reject_prohibited_secrets
from app.models import (
    Dataset,
    Document,
    DocumentChunk,
    DocumentVersion,
    ImportJob,
    new_id,
    utcnow,
)
from app.permissions import PermissionService
from app.storage import MetadataStore, record_audit

DATA_CLASSES = frozenset({"L1", "L2", "L3"})
ACTIVE_STAGES = ("queued", "parsing", "graph_building", "vectorizing")
IN_PROGRESS_STAGES = ("parsing", "graph_building", "vectorizing")
TERMINAL_ERROR_CATEGORIES = frozenset(
    {
        "format_error",
        "unsupported_format",
        "secret_detected",
        "permission_denied",
        "budget_exceeded",
        "source_integrity_failed",
        "document_too_large",
    }
)
TRANSIENT_ERROR_CATEGORIES = frozenset(
    {"backend_unavailable", "transient_io", "timeout", "backend_error"}
)
_SAFE_FILENAME = re.compile(r"[^\w.\- ]+", re.UNICODE)
_DATASET_LOCKS: dict[str, threading.Lock] = {}
_DOCUMENT_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _dataset_lock(dataset_id: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _DATASET_LOCKS.setdefault(dataset_id, threading.Lock())


def _document_lock(document_id: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _DOCUMENT_LOCKS.setdefault(document_id, threading.Lock())


def _run_async(awaitable: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(awaitable)
    # Called from an active event loop (e.g. an async test): run in a helper thread.
    result: dict[str, Any] = {}

    def runner() -> None:
        try:
            result["value"] = asyncio.run(awaitable)
        except BaseException as exc:  # pragma: no cover - re-raised below
            result["error"] = exc

    thread = threading.Thread(target=runner)
    thread.start()
    thread.join()
    if "error" in result:
        raise result["error"]
    return result.get("value")


def _safe_filename(filename: str, fallback_suffix: str) -> str:
    name = Path(filename or "").name.strip()
    name = _SAFE_FILENAME.sub("_", name).strip(" .")
    if not name:
        name = f"document{fallback_suffix}"
    if len(name) > 120:
        stem = Path(name).stem[:100]
        suffix = Path(name).suffix[:19]
        name = f"{stem}{suffix}"
    return name


def _title_from(filename: str, title: str | None) -> str:
    if title is not None and title.strip():
        clean = title.strip()
    else:
        clean = Path(filename or "").stem.strip() or "document"
    if len(clean) > 300:
        clean = clean[:300]
    return clean


def _validate_data_class(data_class: str | None) -> str:
    value = data_class or "L2"
    if value not in DATA_CLASSES:
        raise ValidationError("data_class must be L1, L2 or L3")
    return value


def document_dict(document: Document) -> dict[str, Any]:
    return {
        "id": document.id,
        "source_id": document.id,
        "dataset_id": document.dataset_id,
        "owner_user_id": document.owner_user_id,
        "title": document.title,
        "original_filename": document.original_filename,
        "media_type": document.media_type,
        "data_class": document.data_class,
        "current_version": document.current_version,
        "current_hash": document.current_hash,
        "status": document.status,
        "created_at": _iso(document.created_at),
        "updated_at": _iso(document.updated_at),
    }


def version_dict(version: DocumentVersion) -> dict[str, Any]:
    return {
        "id": version.id,
        "document_id": version.document_id,
        "version": version.version,
        "content_hash": version.content_hash,
        "original_filename": version.original_filename,
        "media_type": version.media_type,
        "data_class": version.data_class,
        "relative_path": version.relative_path,
        "byte_size": version.byte_size,
        "created_by": version.created_by,
        "created_at": _iso(version.created_at),
    }


def chunk_dict(chunk: DocumentChunk) -> dict[str, Any]:
    return {
        "id": chunk.id,
        "document_id": chunk.document_id,
        "version_id": chunk.version_id,
        "version": chunk.version,
        "chunk_index": chunk.chunk_index,
        "start_offset": chunk.start_offset,
        "end_offset": chunk.end_offset,
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
        "text_hash": chunk.text_hash,
        "cognee_data_id": chunk.cognee_data_id,
    }


def job_dict(job: ImportJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "document_id": job.document_id,
        "version_id": job.version_id,
        "dataset_id": job.dataset_id,
        "actor_user_id": job.actor_user_id,
        "stage": job.stage,
        "error_category": job.error_category,
        "error_message": job.error_message,
        "retryable": job.retryable,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "cognee_data_id": job.cognee_data_id,
        "stages": list(job.stages or []),
        "created_at": _iso(job.created_at),
        "updated_at": _iso(job.updated_at),
        "started_at": _iso(job.started_at),
        "finished_at": _iso(job.finished_at),
    }


@dataclass
class ImportSubmission:
    document: dict[str, Any]
    version: dict[str, Any]
    job: dict[str, Any]
    duplicate: bool


class DocumentService:
    """Core-owned import pipeline; UI never touches storage directly."""

    def __init__(
        self,
        store: MetadataStore,
        *,
        adapter: Any | None = None,
        data_dir: str | Path | None = None,
    ):
        self.store = store
        self.permissions = PermissionService(store)
        self.adapter = adapter
        self.data_dir = Path(data_dir) if data_dir is not None else Path(store.data_dir)

    # ----------------------------------------------------------------- helpers
    def _records_root(self) -> Path:
        return self.data_dir / "documents"

    def _version_path(self, version: DocumentVersion) -> Path:
        root = self._records_root().resolve()
        target = (self.data_dir / version.relative_path).resolve()
        if root not in target.parents and target != root:
            raise SourceIntegrityError("document source path escapes the controlled store")
        return target

    def _write_original(self, relative_path: str, data: bytes) -> None:
        target = self.data_dir / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise SourceIntegrityError("original source already exists and is immutable")
        temporary = target.with_name(target.name + ".tmp")
        with temporary.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)

    def _verify_original(self, version: DocumentVersion) -> bytes:
        path = self._version_path(version)
        if not path.is_file():
            raise SourceIntegrityError("original document file is missing")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != version.content_hash:
            raise SourceIntegrityError("original document hash no longer matches its version")
        return data

    def _parse_input(
        self, *, filename: str, media_type: str | None, data: bytes | None, text: str | None
    ) -> tuple[bytes, str, Any]:
        if data is None and text is None:
            raise ValidationError("document content is required")
        raw = data if data is not None else (text or "").encode("utf-8")
        parsed = extract_document(filename, media_type, raw)
        reject_prohibited_secrets(parsed.text)
        return raw, parsed.media_type, parsed

    def _audit(
        self,
        db: Any,
        *,
        actor_user_id: str,
        action: str,
        document_id: str,
        dataset_id: str,
        detail: dict[str, Any],
        outcome: str = "ok",
    ) -> None:
        record_audit(
            db,
            actor_user_id=actor_user_id,
            action=action,
            target_type="document",
            target_id=document_id,
            outcome=outcome,
            detail={"dataset_id": dataset_id, "source": document_id, **detail},
        )

    def _latest_job_for_version(self, db: Any, version_id: str) -> ImportJob | None:
        return db.scalar(
            select(ImportJob)
            .where(ImportJob.version_id == version_id)
            .order_by(ImportJob.created_at.desc())
            .limit(1)
        )

    def _find_duplicate(
        self, db: Any, dataset_id: str, content_hash: str
    ) -> DocumentVersion | None:
        return db.scalar(
            select(DocumentVersion)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(Document.dataset_id == dataset_id, DocumentVersion.content_hash == content_hash)
            .limit(1)
        )

    # --------------------------------------------------------------- submission
    def import_document(
        self,
        actor_user_id: str,
        dataset_id: str,
        *,
        filename: str,
        media_type: str | None = None,
        data: bytes | None = None,
        text: str | None = None,
        title: str | None = None,
        data_class: str | None = None,
    ) -> ImportSubmission:
        self.permissions.authorize(actor_user_id, dataset_id, "write")
        from app.connector_policy import ConnectorPolicyStore

        ConnectorPolicyStore(self.data_dir).require_upload_import()
        resolved_class = _validate_data_class(data_class)
        raw, canonical_type, _parsed = self._parse_input(
            filename=filename, media_type=media_type, data=data, text=text
        )
        content_hash = hashlib.sha256(raw).hexdigest()
        with self.store.session() as db:
            existing_version = self._find_duplicate(db, dataset_id, content_hash)
            if existing_version is not None:
                existing_document = db.get(Document, existing_version.document_id)
                existing_job = self._latest_job_for_version(db, existing_version.id)
                if existing_document is None or existing_job is None:
                    raise SourceIntegrityError("duplicate document metadata is incomplete")
                return ImportSubmission(
                    document=document_dict(existing_document),
                    version=version_dict(existing_version),
                    job=job_dict(existing_job),
                    duplicate=True,
                )
            dataset = db.get(Dataset, dataset_id)
            if dataset is None:
                raise NotFoundError("dataset not found")
            document_id = new_id()
            version_id = new_id()
            safe_name = _safe_filename(filename, ".txt")
            relative_path = f"documents/{dataset_id}/{document_id}/v1/{safe_name}"
            self._write_original(relative_path, raw)
            document = Document(
                id=document_id,
                dataset_id=dataset_id,
                owner_user_id=actor_user_id,
                title=_title_from(filename, title),
                original_filename=safe_name,
                media_type=canonical_type,
                data_class=resolved_class,
                current_version=1,
                current_hash=content_hash,
                status="queued",
            )
            version = DocumentVersion(
                id=version_id,
                document_id=document_id,
                version=1,
                content_hash=content_hash,
                original_filename=safe_name,
                media_type=canonical_type,
                data_class=resolved_class,
                relative_path=relative_path,
                byte_size=len(raw),
                created_by=actor_user_id,
            )
            job = ImportJob(
                document_id=document_id,
                version_id=version_id,
                dataset_id=dataset_id,
                actor_user_id=actor_user_id,
                stage="queued",
                stages=[{"stage": "queued", "at": datetime.now(UTC).isoformat()}],
            )
            db.add_all([document, version, job])
            db.flush()
            self._audit(
                db,
                actor_user_id=actor_user_id,
                action="document.import.queued",
                document_id=document_id,
                dataset_id=dataset_id,
                detail={"version": 1, "data_class": resolved_class, "status": "queued"},
            )
            return ImportSubmission(
                document=document_dict(document),
                version=version_dict(version),
                job=job_dict(job),
                duplicate=False,
            )

    def update_document(
        self,
        actor_user_id: str,
        document_id: str,
        *,
        base_hash: str,
        filename: str,
        media_type: str | None = None,
        data: bytes | None = None,
        text: str | None = None,
        title: str | None = None,
        data_class: str | None = None,
    ) -> ImportSubmission:
        lock = _document_lock(document_id)
        if not lock.acquire(blocking=False):
            raise StaleBaseHashError(
                "another update to this document is already in flight; reload and retry"
            )
        try:
            return self._update_document_locked(
                actor_user_id,
                document_id,
                base_hash=base_hash,
                filename=filename,
                media_type=media_type,
                data=data,
                text=text,
                title=title,
                data_class=data_class,
            )
        finally:
            lock.release()

    def _update_document_locked(
        self,
        actor_user_id: str,
        document_id: str,
        *,
        base_hash: str,
        filename: str,
        media_type: str | None,
        data: bytes | None,
        text: str | None,
        title: str | None,
        data_class: str | None,
    ) -> ImportSubmission:
        document = self._document_for_actor(actor_user_id, document_id, "write")
        if not base_hash or base_hash != document.current_hash:
            raise StaleBaseHashError(
                "base content hash is stale; reload the latest document version before submitting"
            )
        raw, canonical_type, _parsed = self._parse_input(
            filename=filename, media_type=media_type, data=data, text=text
        )
        content_hash = hashlib.sha256(raw).hexdigest()
        with self.store.session() as db:
            current = db.get(Document, document_id)
            if current is None or current.current_hash != base_hash:
                raise StaleBaseHashError(
                    "base content hash is stale; reload the latest document version "
                    "before submitting"
                )
            existing_version = db.scalar(
                select(DocumentVersion).where(
                    DocumentVersion.document_id == document_id,
                    DocumentVersion.content_hash == content_hash,
                )
            )
            if existing_version is not None:
                existing_job = self._latest_job_for_version(db, existing_version.id)
                if existing_job is None:
                    raise SourceIntegrityError("duplicate document metadata is incomplete")
                return ImportSubmission(
                    document=document_dict(current),
                    version=version_dict(existing_version),
                    job=job_dict(existing_job),
                    duplicate=True,
                )
            next_version = current.current_version + 1
            safe_name = _safe_filename(filename, ".txt")
            relative_path = (
                f"documents/{current.dataset_id}/{document_id}/v{next_version}/{safe_name}"
            )
            self._write_original(relative_path, raw)
            resolved_class = _validate_data_class(data_class or current.data_class)
            version = DocumentVersion(
                document_id=document_id,
                version=next_version,
                content_hash=content_hash,
                original_filename=safe_name,
                media_type=canonical_type,
                data_class=resolved_class,
                relative_path=relative_path,
                byte_size=len(raw),
                created_by=actor_user_id,
            )
            db.add(version)
            db.flush()
            current.current_version = next_version
            current.current_hash = content_hash
            current.original_filename = safe_name
            current.media_type = canonical_type
            current.data_class = resolved_class
            current.status = "queued"
            if title is not None and title.strip():
                current.title = _title_from(filename, title)
            current.updated_at = utcnow()
            job = ImportJob(
                document_id=document_id,
                version_id=version.id,
                dataset_id=current.dataset_id,
                actor_user_id=actor_user_id,
                stage="queued",
                stages=[{"stage": "queued", "at": datetime.now(UTC).isoformat()}],
            )
            db.add(job)
            db.flush()
            self._audit(
                db,
                actor_user_id=actor_user_id,
                action="document.version.queued",
                document_id=document_id,
                dataset_id=current.dataset_id,
                detail={"version": next_version, "data_class": resolved_class, "status": "queued"},
            )
            return ImportSubmission(
                document=document_dict(current),
                version=version_dict(version),
                job=job_dict(job),
                duplicate=False,
            )

    # ------------------------------------------------------------------ reads
    def _document_for_actor(
        self, actor_user_id: str, document_id: str, permission: str
    ) -> Document:
        with self.store.session() as db:
            document = db.get(Document, document_id)
            if document is None:
                raise NotFoundError("document not found")
            dataset_id = document.dataset_id
        self.permissions.authorize(actor_user_id, dataset_id, permission)
        return document

    def get_document(self, actor_user_id: str, document_id: str) -> dict[str, Any]:
        self._document_for_actor(actor_user_id, document_id, "read")
        with self.store.session() as db:
            document = db.get(Document, document_id)
            if document is None:
                raise NotFoundError("document not found")
            versions = list(
                db.scalars(
                    select(DocumentVersion)
                    .where(DocumentVersion.document_id == document_id)
                    .order_by(DocumentVersion.version.asc())
                )
            )
            chunks_by_version: dict[str, list[dict[str, Any]]] = {}
            for chunk in db.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == document_id)
                .order_by(DocumentChunk.version.asc(), DocumentChunk.chunk_index.asc())
            ):
                chunks_by_version.setdefault(chunk.version_id, []).append(chunk_dict(chunk))
            return {
                **document_dict(document),
                "versions": [
                    {**version_dict(version), "chunks": chunks_by_version.get(version.id, [])}
                    for version in versions
                ],
            }

    def list_documents(self, actor_user_id: str, dataset_id: str) -> list[dict[str, Any]]:
        self.permissions.authorize(actor_user_id, dataset_id, "read")
        with self.store.session() as db:
            documents = db.scalars(
                select(Document)
                .where(Document.dataset_id == dataset_id)
                .order_by(Document.created_at.asc())
            )
            return [document_dict(document) for document in documents]

    def get_job(self, actor_user_id: str, job_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            job = db.get(ImportJob, job_id)
            if job is None:
                raise NotFoundError("import job not found")
            dataset_id = job.dataset_id
        self.permissions.authorize(actor_user_id, dataset_id, "read")
        return job_dict(job)

    def list_jobs(self, actor_user_id: str, dataset_id: str) -> list[dict[str, Any]]:
        self.permissions.authorize(actor_user_id, dataset_id, "read")
        with self.store.session() as db:
            jobs = db.scalars(
                select(ImportJob)
                .where(ImportJob.dataset_id == dataset_id)
                .order_by(ImportJob.created_at.asc())
            )
            return [job_dict(job) for job in jobs]

    def read_original(
        self, actor_user_id: str, document_id: str, version_number: int
    ) -> tuple[bytes, dict[str, Any]]:
        self._document_for_actor(actor_user_id, document_id, "read")
        with self.store.session() as db:
            version = db.scalar(
                select(DocumentVersion).where(
                    DocumentVersion.document_id == document_id,
                    DocumentVersion.version == version_number,
                )
            )
            if version is None:
                raise NotFoundError("document version not found")
            data = self._verify_original(version)
            return data, version_dict(version)

    def resolve_chunk(self, actor_user_id: str, chunk_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            chunk = db.get(DocumentChunk, chunk_id)
            if chunk is None:
                raise NotFoundError("chunk not found")
            document = db.get(Document, chunk.document_id)
            version = db.get(DocumentVersion, chunk.version_id)
            if document is None or version is None:
                raise SourceIntegrityError("chunk source mapping is incomplete")
            dataset_id = document.dataset_id
            result = {
                **chunk_dict(chunk),
                "source_id": document.id,
                "title": document.title,
                "dataset_id": dataset_id,
                "relative_path": version.relative_path,
                "content_hash": version.content_hash,
                "media_type": version.media_type,
            }
        self.permissions.authorize(actor_user_id, dataset_id, "read")
        return result

    def read_chunk_source(self, actor_user_id: str, chunk_id: str) -> str:
        mapping = self.resolve_chunk(actor_user_id, chunk_id)
        with self.store.session() as db:
            version = db.get(DocumentVersion, mapping["version_id"])
            if version is None:
                raise NotFoundError("document version not found")
            raw = self._verify_original(version)
            parsed = extract_document(version.original_filename, version.media_type, raw)
        return parsed.text[mapping["start_offset"] : mapping["end_offset"]]

    # ---------------------------------------------------------------- pipeline
    def _append_stage(
        self,
        db: Any,
        job: ImportJob,
        stage: str,
        *,
        status: str = "started",
        error_category: str | None = None,
    ) -> None:
        history = list(job.stages or [])
        history.append(
            {
                "stage": stage,
                "status": status,
                "at": datetime.now(UTC).isoformat(),
                **({"error_category": error_category} if error_category else {}),
            }
        )
        job.stages = history

    def _fail_job(
        self,
        job_id: str,
        *,
        category: str,
        message: str,
        retryable: bool,
    ) -> str:
        with self.store.session() as db:
            job = db.get(ImportJob, job_id)
            if job is None:
                raise NotFoundError("import job not found")
            if job.stage in {"ready", "cancelled"}:
                return job.stage
            terminal = category in TERMINAL_ERROR_CATEGORIES or not retryable
            if not terminal and job.attempts >= job.max_attempts:
                terminal = True
            job.stage = "failed"
            job.error_category = category
            job.error_message = message[:300]
            job.retryable = not terminal
            job.finished_at = utcnow()
            job.updated_at = utcnow()
            self._append_stage(db, job, "failed", status="failed", error_category=category)
            document = db.get(Document, job.document_id)
            if document is not None:
                document.status = "failed"
                document.updated_at = utcnow()
            self._audit(
                db,
                actor_user_id=job.actor_user_id,
                action="document.import.failed",
                document_id=job.document_id,
                dataset_id=job.dataset_id,
                detail={"error_category": category, "status": "failed"},
                outcome="failed",
            )
            return "failed"

    def process_job(self, job_id: str) -> str:
        """Run/resume one job; returns resulting stage or 'deferred' while dataset is busy."""
        with self.store.session() as db:
            job = db.get(ImportJob, job_id)
            if job is None:
                raise NotFoundError("import job not found")
            dataset_id = job.dataset_id
            stage = job.stage
            retryable = job.retryable
            attempts = job.attempts
            max_attempts = job.max_attempts
        if stage in {"ready", "cancelled"}:
            return stage
        if stage == "failed" and (not retryable or attempts >= max_attempts):
            return "failed"

        lock = _dataset_lock(dataset_id)
        if not lock.acquire(blocking=False):
            return "deferred"
        try:
            with self.store.session() as db:
                job = db.get(ImportJob, job_id)
                if job is None:
                    raise NotFoundError("import job not found")
                if job.stage in {"ready", "cancelled"}:
                    return job.stage
                busy = db.scalar(
                    select(ImportJob.id).where(
                        ImportJob.dataset_id == job.dataset_id,
                        ImportJob.id != job.id,
                        ImportJob.stage.in_(["graph_building", "vectorizing"]),
                    )
                )
                if busy is not None:
                    return "deferred"
                job.attempts += 1
                job.started_at = job.started_at or utcnow()
                job.updated_at = utcnow()
                job.error_category = None
                job.error_message = None
                job.finished_at = None
                job.stage = "parsing"
                self._append_stage(db, job, "parsing")
                document = db.get(Document, job.document_id)
                if document is not None:
                    document.status = "parsing"
                    document.updated_at = utcnow()
                version_id = job.version_id
                actor_user_id = job.actor_user_id
                attempt_number = job.attempts

            try:
                with self.store.session() as db:
                    version = db.get(DocumentVersion, version_id)
                    if version is None:
                        raise SourceIntegrityError("document version is missing")
                    filename = version.original_filename
                    media_type = version.media_type
                    data = self._verify_original(version)
                    parsed = extract_document(filename, media_type, data)
                    reject_prohibited_secrets(parsed.text)
                    spans = chunk_text(parsed)
                    db.execute(delete(DocumentChunk).where(DocumentChunk.version_id == version_id))
                    chunks: list[DocumentChunk] = []
                    for span in spans:
                        chunk = DocumentChunk(
                            document_id=version.document_id,
                            version_id=version.id,
                            version=version.version,
                            chunk_index=span.index,
                            start_offset=span.start,
                            end_offset=span.end,
                            page_start=span.page_start,
                            page_end=span.page_end,
                            text_hash=hashlib.sha256(
                                parsed.text[span.start : span.end].encode("utf-8")
                            ).hexdigest(),
                        )
                        db.add(chunk)
                        chunks.append(chunk)
                    job = db.get(ImportJob, job_id)
                    if job is None:
                        raise NotFoundError("import job not found")
                    self._append_stage(db, job, "parsing", status="completed")
                    job.stage = "graph_building"
                    job.updated_at = utcnow()
                    self._append_stage(db, job, "graph_building")
                    document = db.get(Document, job.document_id)
                    if document is not None:
                        document.status = "graph_building"
                        document.updated_at = utcnow()
                    chunk_payload = [
                        {
                            "chunk_id": chunk.id,
                            "index": chunk.chunk_index,
                            "start_offset": chunk.start_offset,
                            "end_offset": chunk.end_offset,
                            "page_start": chunk.page_start,
                            "page_end": chunk.page_end,
                            "text": parsed.text[chunk.start_offset : chunk.end_offset],
                        }
                        for chunk in chunks
                    ]
                    title = document.title if document is not None else filename
                    content_hash = version.content_hash
                self._run_graph_stage(
                    job_id=job_id,
                    version_id=version_id,
                    actor_user_id=actor_user_id,
                    dataset_id=dataset_id,
                    title=title,
                    content_hash=content_hash,
                    chunks=chunk_payload,
                )
                if self.adapter is not None:
                    with self.store.session() as db:
                        job = db.get(ImportJob, job_id)
                        if job is None:
                            raise NotFoundError("import job not found")
                        self._append_stage(db, job, "graph_building", status="completed")
                        self._append_stage(db, job, "vectorizing")
                        job.stage = "vectorizing"
                        job.updated_at = utcnow()
                        document = db.get(Document, job.document_id)
                        if document is not None:
                            document.status = "vectorizing"
                            document.updated_at = utcnow()
                else:
                    with self.store.session() as db:
                        job = db.get(ImportJob, job_id)
                        if job is None:
                            raise NotFoundError("import job not found")
                        self._append_stage(db, job, "graph_building", status="completed")
                        self._append_stage(db, job, "vectorizing")
                        job.stage = "vectorizing"
                        job.updated_at = utcnow()
                with self.store.session() as db:
                    job = db.get(ImportJob, job_id)
                    if job is None:
                        raise NotFoundError("import job not found")
                    if job.stage == "cancelled":
                        return "cancelled"
                    self._append_stage(db, job, "vectorizing", status="completed")
                    job.stage = "ready"
                    job.error_category = None
                    job.error_message = None
                    job.retryable = False
                    job.finished_at = utcnow()
                    job.updated_at = utcnow()
                    self._append_stage(db, job, "ready", status="completed")
                    document = db.get(Document, job.document_id)
                    if document is not None:
                        document.status = "ready"
                        document.updated_at = utcnow()
                    self._audit(
                        db,
                        actor_user_id=job.actor_user_id,
                        action="document.import.ready",
                        document_id=job.document_id,
                        dataset_id=job.dataset_id,
                        detail={"status": "ready"},
                    )
                return "ready"
            except (UnsupportedFormatError, DocumentTooLargeError) as exc:
                return self._fail_job(
                    job_id, category="format_error", message=str(exc), retryable=False
                )
            except SecretDetectedError as exc:
                return self._fail_job(
                    job_id, category="secret_detected", message=str(exc), retryable=False
                )
            except SourceIntegrityError as exc:
                return self._fail_job(
                    job_id, category="source_integrity_failed", message=str(exc), retryable=False
                )
            except ForbiddenError as exc:
                return self._fail_job(
                    job_id, category="permission_denied", message=str(exc), retryable=False
                )
            except (TimeoutError, ConnectionError) as exc:
                return self._fail_job(
                    job_id,
                    category="backend_unavailable",
                    message=f"index backend unavailable: {type(exc).__name__}",
                    retryable=True,
                )
            except Exception as exc:  # backend errors are retried with a bounded budget
                if attempt_number >= max_attempts:
                    return self._fail_job(
                        job_id,
                        category="backend_error",
                        message=f"index backend failed after retries: {type(exc).__name__}",
                        retryable=True,
                    )
                return self._fail_job(
                    job_id,
                    category="backend_error",
                    message=f"index backend error: {type(exc).__name__}",
                    retryable=True,
                )
        finally:
            lock.release()

    def _run_graph_stage(
        self,
        *,
        job_id: str,
        version_id: str,
        actor_user_id: str,
        dataset_id: str,
        title: str,
        content_hash: str,
        chunks: list[dict[str, Any]],
    ) -> None:
        if self.adapter is None:
            with self.store.session() as db:
                job = db.get(ImportJob, job_id)
                if job is not None:
                    job.cognee_data_id = job.cognee_data_id or f"local-{job.id[:24]}"
                    for chunk in db.scalars(
                        select(DocumentChunk).where(DocumentChunk.version_id == version_id)
                    ):
                        chunk.cognee_data_id = chunk.cognee_data_id or job.cognee_data_id
            return
        with self.store.session() as db:
            job = db.get(ImportJob, job_id)
            if job is None:
                raise NotFoundError("import job not found")
            already_remembered = job.cognee_data_id is not None
            dataset = db.get(Dataset, dataset_id)
            provisioned = bool(dataset and dataset.cognee_dataset_id)
        if not provisioned:
            _run_async(self.adapter.provision_dataset(actor_user_id, dataset_id))
        if not already_remembered:
            payload = {
                "source_id": version_id,
                "title": title,
                "content_hash": content_hash,
                "chunks": chunks,
            }
            result = _run_async(
                self.adapter.remember(
                    actor_user_id, dataset_id, payload, session_id=f"import-{job_id}"
                )
            )
            data_id = getattr(result, "id", None)
            marker = str(data_id) if data_id is not None else f"remembered-{job_id[:24]}"
            with self.store.session() as db:
                job = db.get(ImportJob, job_id)
                if job is None:
                    raise NotFoundError("import job not found")
                job.cognee_data_id = marker[:64]
                job.updated_at = utcnow()
                for chunk in db.scalars(
                    select(DocumentChunk).where(DocumentChunk.version_id == version_id)
                ):
                    chunk.cognee_data_id = marker[:64]
        _run_async(self.adapter.improve(actor_user_id, dataset_id))

    def process_pending(self, *, dataset_id: str | None = None, limit: int = 50) -> list[str]:
        processed: list[str] = []
        for _ in range(limit):
            with self.store.session() as db:
                query = select(ImportJob.id).where(
                    (ImportJob.stage.in_(list(ACTIVE_STAGES)))
                    | (
                        (ImportJob.stage == "failed")
                        & (ImportJob.retryable.is_(True))
                        & (ImportJob.attempts < ImportJob.max_attempts)
                    )
                )
                if dataset_id is not None:
                    query = query.where(ImportJob.dataset_id == dataset_id)
                candidates = list(db.scalars(query.order_by(ImportJob.created_at.asc())))
            progressed = False
            for job_id in candidates:
                outcome = self.process_job(job_id)
                if outcome == "deferred":
                    continue
                processed.append(job_id)
                progressed = True
                break
            if not progressed:
                break
        return processed

    def recover_interrupted_jobs(self) -> int:
        """On start-up, persist that previously in-flight jobs are resumable work again."""
        count = 0
        with self.store.session() as db:
            jobs = list(
                db.scalars(select(ImportJob).where(ImportJob.stage.in_(list(IN_PROGRESS_STAGES))))
            )
            for job in jobs:
                self._append_stage(db, job, "queued", status="recovered")
                job.stage = "queued"
                job.updated_at = utcnow()
                document = db.get(Document, job.document_id)
                if document is not None and document.status in IN_PROGRESS_STAGES:
                    document.status = "queued"
                count += 1
        return count

    def retry_job(self, actor_user_id: str, job_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            job = db.get(ImportJob, job_id)
            if job is None:
                raise NotFoundError("import job not found")
            dataset_id = job.dataset_id
        self.permissions.authorize(actor_user_id, dataset_id, "write")
        with self.store.session() as db:
            job = db.get(ImportJob, job_id)
            if job is None:
                raise NotFoundError("import job not found")
            if job.stage in {"queued", "parsing", "graph_building", "vectorizing"}:
                return job_dict(job)
            if job.stage == "cancelled":
                raise ConflictError("cancelled jobs cannot be retried")
            if job.stage == "ready":
                return job_dict(job)
            if job.stage == "failed" and job.error_category in TERMINAL_ERROR_CATEGORIES:
                raise JobTerminalError(
                    "job failed with a terminal format, permission or budget error "
                    "and cannot be retried"
                )
            job.stage = "queued"
            job.error_category = None
            job.error_message = None
            job.retryable = True
            job.attempts = 0
            job.finished_at = None
            job.updated_at = utcnow()
            self._append_stage(db, job, "queued", status="retry_requested")
            document = db.get(Document, job.document_id)
            if document is not None:
                document.status = "queued"
                document.updated_at = utcnow()
            self._audit(
                db,
                actor_user_id=actor_user_id,
                action="document.import.retry",
                document_id=job.document_id,
                dataset_id=job.dataset_id,
                detail={"version": None, "status": "queued"},
            )
            return job_dict(job)

    def cancel_job(self, actor_user_id: str, job_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            job = db.get(ImportJob, job_id)
            if job is None:
                raise NotFoundError("import job not found")
            dataset_id = job.dataset_id
        self.permissions.authorize(actor_user_id, dataset_id, "write")
        with self.store.session() as db:
            job = db.get(ImportJob, job_id)
            if job is None:
                raise NotFoundError("import job not found")
            if job.stage == "ready":
                raise ConflictError("completed import cannot be cancelled")
            if job.stage == "cancelled":
                return job_dict(job)
            job.stage = "cancelled"
            job.finished_at = utcnow()
            job.updated_at = utcnow()
            self._append_stage(db, job, "cancelled", status="cancelled")
            document = db.get(Document, job.document_id)
            if document is not None:
                document.status = "cancelled"
                document.updated_at = utcnow()
            return job_dict(job)

    def wait_for_job(self, job_id: str, *, timeout: float = 10.0) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self.store.session() as db:
                job = db.get(ImportJob, job_id)
                if job is None:
                    raise NotFoundError("import job not found")
                stage = job.stage
            if stage in {"ready", "failed", "cancelled"}:
                break
            time.sleep(0.01)
        with self.store.session() as db:
            job = db.get(ImportJob, job_id)
            if job is None:
                raise NotFoundError("import job not found")
            return job_dict(job)

    def cleanup_submission_files(self, document_id: str) -> None:
        """Disposable-test helper only; production deletion goes through Step 11 ledger."""
        target = self._records_root() / document_id
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)


__all__ = [
    "DocumentService",
    "ImportSubmission",
    "chunk_dict",
    "document_dict",
    "job_dict",
    "version_dict",
]
