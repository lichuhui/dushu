"""Memory modes, learning consent/jobs, explicit saves and conflict-safe facts (Step 07)."""

from __future__ import annotations

import asyncio
import inspect
import threading
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select

from app.documents import DocumentService
from app.errors import (
    ConflictError,
    ConsentRequiredError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.importers import reject_prohibited_secrets
from app.models import (
    AclGrant,
    AnswerFeedback,
    AnswerRecord,
    Dataset,
    LearningJob,
    MemoryConsent,
    MemoryEntry,
    MemorySavePreview,
    MemorySession,
    Project,
    SessionMessage,
    User,
    new_id,
    utcnow,
)
from app.permissions import PermissionService
from app.storage import record_audit

MEMORY_MODES = ("temporary", "standard", "learning")
STANDARD_TTL_HOURS = 72
PREVIEW_TTL_MINUTES = 15
ENTRY_KINDS = ("decision", "preference", "event", "task", "fact")

MODE_SCOPE_LABELS = {
    "temporary": "临时模式: 不写会话记忆, 不保存问答, 不做长期沉淀",
    "standard": "标准模式: 仅保存短期问答, 72 小时后自动过期, 不自动写入长期记忆",
    "learning": "学习模式: 已事前同意, 会话结束后执行 improve 任务, 问答与轨迹可能进入长期记忆",
}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _now(now: datetime | None = None) -> datetime:
    return now or utcnow()


def _normalize_text(text: str) -> str:
    return " ".join((text or "").split())


def _run_async(awaitable: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(awaitable)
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


def classify_conflict(
    existing_texts: list[str],
    incoming_text: str,
    *,
    supersedes: bool = False,
) -> str:
    """Deterministic conflict classification for labeled fixture accuracy checks.

    Returns one of: duplicate, supersedes, disputed, new.
    """

    normalized = _normalize_text(incoming_text)
    existing = [_normalize_text(item) for item in existing_texts]
    if normalized in existing:
        return "duplicate"
    if supersedes:
        return "supersedes"
    if existing:
        return "disputed"
    return "new"


class MemoryService:
    """Application-owned memory modes, consent, explicit saves and conflict history."""

    def __init__(self, store: Any, adapter: Any = None) -> None:
        self.store = store
        self.adapter = adapter
        self.permissions = PermissionService(store)
        self.documents = DocumentService(store, adapter=adapter)

    # ------------------------------------------------------------------ helpers
    def _actor(self, db: Any, actor_user_id: str) -> User:
        user = db.get(User, actor_user_id)
        if user is None or user.disabled:
            raise ForbiddenError("unknown or disabled user")
        return user

    def _consent_row(self, db: Any, user_id: str, *, create: bool = False) -> MemoryConsent | None:
        row = db.get(MemoryConsent, user_id)
        if row is None and create:
            now = _now()
            row = MemoryConsent(
                user_id=user_id,
                learning_consent=False,
                consent_version=0,
                granted_at=None,
                updated_at=now,
            )
            db.add(row)
            db.flush()
        return row

    def _consent_dict(self, row: MemoryConsent | None, user_id: str) -> dict[str, Any]:
        if row is None:
            return {
                "user_id": user_id,
                "learning_consent": False,
                "consent_version": 0,
                "granted_at": None,
                "updated_at": None,
            }
        return {
            "user_id": row.user_id,
            "learning_consent": bool(row.learning_consent),
            "consent_version": row.consent_version,
            "granted_at": _iso(row.granted_at),
            "updated_at": _iso(row.updated_at),
        }

    def _session_dict(self, session: MemorySession, message_count: int = 0) -> dict[str, Any]:
        return {
            "id": session.id,
            "user_id": session.user_id,
            "project_id": session.project_id,
            "dataset_id": session.dataset_id,
            "mode": session.mode,
            "status": session.status,
            "scope_label": MODE_SCOPE_LABELS[session.mode],
            "message_count": message_count,
            "created_at": _iso(session.created_at),
            "expires_at": _iso(session.expires_at),
            "ended_at": _iso(session.ended_at),
            "updated_at": _iso(session.updated_at),
        }

    def _entry_dict(
        self,
        entry: MemoryEntry,
        *,
        project_name: str | None = None,
        dataset_name: str | None = None,
    ) -> dict[str, Any]:
        return {
            "id": entry.id,
            "user_id": entry.user_id,
            "project_id": entry.project_id,
            "project_name": project_name,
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

    def _job_dict(self, job: LearningJob) -> dict[str, Any]:
        return {
            "id": job.id,
            "memory_session_id": job.memory_session_id,
            "user_id": job.user_id,
            "project_id": job.project_id,
            "dataset_id": job.dataset_id,
            "status": job.status,
            "consent_version": job.consent_version,
            "attempts": job.attempts,
            "max_attempts": job.max_attempts,
            "error_category": job.error_category,
            "output_memory_ids": list(job.output_memory_ids or []),
            "created_at": _iso(job.created_at),
            "updated_at": _iso(job.updated_at),
            "started_at": _iso(job.started_at),
            "finished_at": _iso(job.finished_at),
        }

    def _preview_dict(
        self,
        preview: MemorySavePreview,
        *,
        project_name: str,
        dataset_name: str,
        is_private: bool,
        existing: list[MemoryEntry] | None = None,
    ) -> dict[str, Any]:
        return {
            "preview_id": preview.id,
            "status": preview.status,
            "kind": preview.kind,
            "text": preview.text,
            "fact_key": preview.fact_key,
            "destination": {
                "project_id": preview.project_id,
                "project_name": project_name,
                "dataset_id": preview.dataset_id,
                "dataset_name": dataset_name,
                "is_private": is_private,
            },
            "source_chunk_id": preview.source_chunk_id,
            "source_version": preview.source_version,
            "existing_entries": [
                {"id": item.id, "text": item.text, "status": item.status} for item in existing or []
            ],
            "expires_at": _iso(preview.expires_at),
            "created_at": _iso(preview.created_at),
            "decided_at": _iso(preview.decided_at),
            "entry_id": preview.entry_id,
        }

    def _can_read_entry(self, db: Any, actor_id: str, entry: MemoryEntry) -> bool:
        if entry.user_id == actor_id:
            return True
        actor = db.get(User, actor_id)
        if actor is None or actor.disabled:
            return False
        if actor.is_owner:
            return True
        dataset = db.get(Dataset, entry.dataset_id)
        if dataset is None:
            return False
        if dataset.owner_user_id == actor_id:
            return True
        project = db.get(Project, dataset.project_id)
        if project is not None and project.owner_user_id == actor_id:
            return True
        grant = db.scalar(
            select(AclGrant).where(
                AclGrant.dataset_id == dataset.id,
                AclGrant.user_id == actor_id,
                AclGrant.revoked_at.is_(None),
            )
        )
        return bool(grant and "read" in (grant.permissions or []))

    # ------------------------------------------------------------ consent & modes
    def get_consent(self, actor_user_id: str) -> dict[str, Any]:
        with self.store.session() as db:
            self._actor(db, actor_user_id)
            row = self._consent_row(db, actor_user_id)
            return {
                **self._consent_dict(row, actor_user_id),
                "modes": [
                    {"mode": mode, "scope_label": MODE_SCOPE_LABELS[mode]} for mode in MEMORY_MODES
                ],
                "standard_ttl_hours": STANDARD_TTL_HOURS,
            }

    def set_learning_consent(self, actor_user_id: str, consent: bool) -> dict[str, Any]:
        now = _now()
        cancelled: list[str] = []
        with self.store.session() as db:
            self._actor(db, actor_user_id)
            row = self._consent_row(db, actor_user_id, create=True)
            assert row is not None
            changed = bool(row.learning_consent) != bool(consent)
            if changed:
                row.consent_version += 1
            row.learning_consent = bool(consent)
            row.granted_at = now if consent else None
            row.updated_at = now
            if not consent:
                jobs = list(
                    db.scalars(
                        select(LearningJob).where(
                            LearningJob.user_id == actor_user_id,
                            LearningJob.status.in_(["queued", "running"]),
                        )
                    )
                )
                for job in jobs:
                    job.status = "cancelled"
                    job.error_category = "consent_withdrawn"
                    job.finished_at = now
                    job.updated_at = now
                    cancelled.append(job.id)
                    record_audit(
                        db,
                        actor_user_id=actor_user_id,
                        action="learning_job.cancelled",
                        target_type="learning_job",
                        target_id=job.id,
                        detail={
                            "status": "cancelled",
                            "error_category": "consent_withdrawn",
                            "consent_version": row.consent_version,
                        },
                    )
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="memory_consent.granted" if consent else "memory_consent.withdrawn",
                target_type="memory_consent",
                target_id=actor_user_id,
                detail={
                    "status": "learning" if consent else "standard",
                    "consent_version": row.consent_version,
                    "entry_count": len(cancelled),
                },
            )
            result = self._consent_dict(row, actor_user_id)
        return {**result, "cancelled_jobs": cancelled}

    # ----------------------------------------------------------- sessions & TTL
    def create_session(
        self,
        actor_user_id: str,
        *,
        project_id: str,
        dataset_id: str,
        mode: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        mode = (mode or "").strip().lower()
        if mode not in MEMORY_MODES:
            raise ValidationError("memory mode must be temporary, standard or learning")
        moment = _now(now)
        self.permissions.authorize(actor_user_id, dataset_id, "read")
        with self.store.session() as db:
            self._actor(db, actor_user_id)
            project = db.get(Project, project_id)
            if project is None:
                raise NotFoundError("project not found")
            dataset = db.get(Dataset, dataset_id)
            if dataset is None or dataset.project_id != project.id:
                raise ForbiddenError("dataset is outside the requested project")
            if mode == "learning":
                consent = self._consent_row(db, actor_user_id)
                if consent is None or not consent.learning_consent:
                    raise ConsentRequiredError(
                        "learning mode requires prior explicit consent; no session was created"
                    )
            expires_at = (
                moment + timedelta(hours=STANDARD_TTL_HOURS) if mode == "standard" else None
            )
            session = MemorySession(
                id=new_id(),
                user_id=actor_user_id,
                project_id=project.id,
                dataset_id=dataset.id,
                mode=mode,
                status="active",
                created_at=moment,
                expires_at=expires_at,
                updated_at=moment,
            )
            db.add(session)
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="memory_session.created",
                target_type="memory_session",
                target_id=session.id,
                detail={"dataset_id": dataset.id, "mode": mode, "status": "active"},
            )
            db.flush()
            return self._session_dict(session, 0)

    def record_exchange(
        self,
        actor_user_id: str,
        session_id: str,
        *,
        question: str,
        answer: str,
        citation_ids: list[str] | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if not isinstance(question, str) or not question.strip():
            raise ValidationError("question must not be empty")
        if not isinstance(answer, str) or not answer.strip():
            raise ValidationError("answer must not be empty")
        if len(question) > 8000 or len(answer) > 8000:
            raise ValidationError("session exchange content is limited to 8000 characters")
        moment = _now(now)
        self.cleanup_expired(now=moment)
        with self.store.session() as db:
            self._actor(db, actor_user_id)
            session = db.get(MemorySession, session_id)
            if session is None:
                raise NotFoundError("memory session not found")
            if session.user_id != actor_user_id:
                raise ForbiddenError("memory session belongs to another user")
            if session.status != "active":
                raise ConflictError("memory session is not active")
            if session.mode == "temporary":
                record_audit(
                    db,
                    actor_user_id=actor_user_id,
                    action="memory_exchange.skipped",
                    target_type="memory_session",
                    target_id=session.id,
                    detail={
                        "dataset_id": session.dataset_id,
                        "mode": "temporary",
                        "status": "skipped",
                        "entry_count": 0,
                    },
                )
                return {
                    "session_id": session.id,
                    "mode": session.mode,
                    "persisted": False,
                    "reason": "temporary_mode",
                    "message_count": 0,
                }
            db.add(
                SessionMessage(
                    id=new_id(),
                    memory_session_id=session.id,
                    role="user",
                    content=question,
                    citation_ids=[],
                    created_at=moment,
                )
            )
            db.add(
                SessionMessage(
                    id=new_id(),
                    memory_session_id=session.id,
                    role="assistant",
                    content=answer,
                    citation_ids=list(citation_ids or []),
                    created_at=moment,
                )
            )
            session.updated_at = moment
            db.flush()
            count = len(
                list(
                    db.scalars(
                        select(SessionMessage.id).where(
                            SessionMessage.memory_session_id == session.id
                        )
                    )
                )
            )
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="memory_exchange.recorded",
                target_type="memory_session",
                target_id=session.id,
                detail={
                    "dataset_id": session.dataset_id,
                    "mode": session.mode,
                    "status": "recorded",
                    "entry_count": 2,
                },
            )
            return {
                "session_id": session.id,
                "mode": session.mode,
                "persisted": True,
                "reason": None,
                "message_count": count,
            }

    def cleanup_expired(self, now: datetime | None = None) -> dict[str, int]:
        moment = _now(now)
        expired_sessions = 0
        purged_messages = 0
        with self.store.session() as db:
            sessions = list(
                db.scalars(
                    select(MemorySession).where(
                        MemorySession.expires_at.is_not(None),
                        MemorySession.expires_at <= moment,
                        MemorySession.status.in_(["active", "ended"]),
                    )
                )
            )
            for session in sessions:
                message_count = len(
                    list(
                        db.scalars(
                            select(SessionMessage.id).where(
                                SessionMessage.memory_session_id == session.id
                            )
                        )
                    )
                )
                db.execute(
                    delete(SessionMessage).where(SessionMessage.memory_session_id == session.id)
                )
                session.status = "expired"
                session.updated_at = moment
                expired_sessions += 1
                purged_messages += message_count
                record_audit(
                    db,
                    actor_user_id=session.user_id,
                    action="memory_session.expired",
                    target_type="memory_session",
                    target_id=session.id,
                    detail={
                        "dataset_id": session.dataset_id,
                        "mode": session.mode,
                        "status": "expired",
                        "entry_count": message_count,
                    },
                )
            return {"expired_sessions": expired_sessions, "purged_messages": purged_messages}

    def _message_count(self, db: Any, session_id: str) -> int:
        return len(
            list(
                db.scalars(
                    select(SessionMessage.id).where(SessionMessage.memory_session_id == session_id)
                )
            )
        )

    def list_sessions(
        self, actor_user_id: str, *, project_id: str | None = None, now: datetime | None = None
    ) -> list[dict[str, Any]]:
        self.cleanup_expired(now=now)
        with self.store.session() as db:
            self._actor(db, actor_user_id)
            query = select(MemorySession).where(MemorySession.user_id == actor_user_id)
            if project_id:
                query = query.where(MemorySession.project_id == project_id)
            sessions = list(db.scalars(query.order_by(MemorySession.created_at.desc())))
            return [self._session_dict(item, self._message_count(db, item.id)) for item in sessions]

    def get_session_detail(self, actor_user_id: str, session_id: str) -> dict[str, Any]:
        self.cleanup_expired()
        with self.store.session() as db:
            self._actor(db, actor_user_id)
            session = db.get(MemorySession, session_id)
            if session is None:
                raise NotFoundError("memory session not found")
            if session.user_id != actor_user_id:
                raise ForbiddenError("memory session belongs to another user")
            messages = list(
                db.scalars(
                    select(SessionMessage)
                    .where(SessionMessage.memory_session_id == session.id)
                    .order_by(SessionMessage.created_at.asc())
                )
            )
            payload = self._session_dict(session, len(messages))
            payload["messages"] = [
                {
                    "id": message.id,
                    "role": message.role,
                    "content": message.content,
                    "citation_ids": list(message.citation_ids or []),
                    "created_at": _iso(message.created_at),
                }
                for message in messages
            ]
            return payload

    def end_session(
        self,
        actor_user_id: str,
        session_id: str,
        *,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        moment = _now(now)
        self.cleanup_expired(now=moment)
        with self.store.session() as db:
            self._actor(db, actor_user_id)
            session = db.get(MemorySession, session_id)
            if session is None:
                raise NotFoundError("memory session not found")
            if session.user_id != actor_user_id:
                raise ForbiddenError("memory session belongs to another user")
            job = db.scalar(select(LearningJob).where(LearningJob.memory_session_id == session.id))
            if session.status == "expired":
                raise ConflictError("memory session already expired")
            if session.status == "active":
                if session.mode == "learning":
                    consent = self._consent_row(db, actor_user_id)
                    if consent is None or not consent.learning_consent:
                        raise ConsentRequiredError(
                            "learning consent is not active; no learning job was queued"
                        )
                    if job is None:
                        job = LearningJob(
                            id=new_id(),
                            memory_session_id=session.id,
                            user_id=actor_user_id,
                            project_id=session.project_id,
                            dataset_id=session.dataset_id,
                            status="queued",
                            consent_version=consent.consent_version,
                            attempts=0,
                            max_attempts=3,
                            output_memory_ids=[],
                            created_at=moment,
                            updated_at=moment,
                        )
                        db.add(job)
                        record_audit(
                            db,
                            actor_user_id=actor_user_id,
                            action="learning_job.queued",
                            target_type="learning_job",
                            target_id=job.id,
                            detail={
                                "dataset_id": session.dataset_id,
                                "mode": "learning",
                                "status": "queued",
                                "job_id": job.id,
                            },
                        )
                if session.mode == "temporary":
                    db.execute(
                        delete(SessionMessage).where(SessionMessage.memory_session_id == session.id)
                    )
                session.status = "ended"
                session.ended_at = moment
                session.updated_at = moment
                record_audit(
                    db,
                    actor_user_id=actor_user_id,
                    action="memory_session.ended",
                    target_type="memory_session",
                    target_id=session.id,
                    detail={
                        "dataset_id": session.dataset_id,
                        "mode": session.mode,
                        "status": "ended",
                    },
                )
            db.flush()
            count = self._message_count(db, session.id)
            return {
                "session": self._session_dict(session, count),
                "learning_job": self._job_dict(job) if job is not None else None,
            }

    # ----------------------------------------------------------- learning jobs
    def recover_learning_jobs(self) -> int:
        now = _now()
        recovered = 0
        with self.store.session() as db:
            jobs = list(db.scalars(select(LearningJob).where(LearningJob.status == "running")))
            for job in jobs:
                job.status = "queued"
                job.error_category = "restart_recovered"
                job.updated_at = now
                recovered += 1
        return recovered

    def _invoke_improve(self, payload: dict[str, Any]) -> Any:
        if self.adapter is None:
            return None
        improve = getattr(self.adapter, "improve", None)
        if improve is None:
            return None
        result = improve(**payload)
        if inspect.isawaitable(result):
            return _run_async(result)
        return result

    def _process_one(self, job_id: str) -> dict[str, Any] | None:
        now = _now()
        with self.store.session() as db:
            job = db.get(LearningJob, job_id)
            if job is None:
                return None
            if job.status not in {"queued", "running"}:
                return self._job_dict(job)
            consent = self._consent_row(db, job.user_id)
            if (
                consent is None
                or not consent.learning_consent
                or consent.consent_version != job.consent_version
            ):
                job.status = "cancelled"
                job.error_category = "consent_invalid"
                job.finished_at = now
                job.updated_at = now
                record_audit(
                    db,
                    actor_user_id=job.user_id,
                    action="learning_job.cancelled",
                    target_type="learning_job",
                    target_id=job.id,
                    detail={
                        "dataset_id": job.dataset_id,
                        "mode": "learning",
                        "status": "cancelled",
                        "job_id": job.id,
                    },
                )
                return self._job_dict(job)
            job.status = "running"
            job.attempts += 1
            job.started_at = job.started_at or now
            job.updated_at = now
            job.error_category = None
            session = db.get(MemorySession, job.memory_session_id)
            session_id = job.memory_session_id
            user_id = job.user_id
            dataset_id = job.dataset_id
            existing_output = list(job.output_memory_ids or [])
            if existing_output:
                job.status = "completed"
                job.finished_at = now
                return self._job_dict(job)
            messages = list(
                db.scalars(
                    select(SessionMessage)
                    .where(SessionMessage.memory_session_id == session_id)
                    .order_by(SessionMessage.created_at.asc())
                )
            )
            message_payload = [
                {"role": message.role, "content": message.content} for message in messages
            ]
            if session is not None:
                session.updated_at = now

        try:
            self._invoke_improve(
                {
                    "user_id": user_id,
                    "dataset_id": dataset_id,
                    "session_id": session_id,
                    "messages": message_payload,
                }
            )
        except Exception:
            with self.store.session() as db:
                failed = db.get(LearningJob, job_id)
                if failed is None:
                    return None
                failed.error_category = "backend_unavailable"
                failed.updated_at = _now()
                if failed.attempts >= failed.max_attempts:
                    failed.status = "failed"
                    failed.finished_at = failed.updated_at
                else:
                    failed.status = "queued"
                return self._job_dict(failed)

        with self.store.session() as db:
            job = db.get(LearningJob, job_id)
            if job is None:
                return None
            if job.status == "completed" and job.output_memory_ids:
                return self._job_dict(job)
            consent = self._consent_row(db, job.user_id)
            if (
                consent is None
                or not consent.learning_consent
                or consent.consent_version != job.consent_version
            ):
                job.status = "cancelled"
                job.error_category = "consent_invalid"
                job.finished_at = _now()
                job.updated_at = job.finished_at
                return self._job_dict(job)
            existing = db.scalar(
                select(MemoryEntry).where(MemoryEntry.source_learning_job_id == job.id)
            )
            entry_ids: list[str] = []
            if existing is not None:
                entry_ids = [existing.id]
            elif message_payload:
                summary_parts = [f"{item['role']}: {item['content']}" for item in message_payload]
                summary = "学习模式会话沉淀: " + " | ".join(summary_parts)
                entry = MemoryEntry(
                    id=new_id(),
                    user_id=job.user_id,
                    project_id=job.project_id,
                    dataset_id=job.dataset_id,
                    kind="event",
                    text=summary[:2000],
                    status="current",
                    fact_key=None,
                    supersedes_id=None,
                    superseded_by_id=None,
                    conflict_with_ids=[],
                    origin="learning",
                    source_document_id=None,
                    source_chunk_id=None,
                    source_version=None,
                    source_learning_job_id=job.id,
                    confirmed_by=job.user_id,
                    created_at=_now(),
                    updated_at=_now(),
                )
                db.add(entry)
                db.flush()
                entry_ids = [entry.id]
                record_audit(
                    db,
                    actor_user_id=job.user_id,
                    action="memory_entry.created",
                    target_type="memory_entry",
                    target_id=entry.id,
                    detail={
                        "dataset_id": job.dataset_id,
                        "kind": "event",
                        "origin": "learning",
                        "status": "current",
                        "job_id": job.id,
                    },
                )
            job.output_memory_ids = entry_ids
            job.status = "completed"
            job.error_category = None
            job.finished_at = _now()
            job.updated_at = job.finished_at
            record_audit(
                db,
                actor_user_id=job.user_id,
                action="learning_job.completed",
                target_type="learning_job",
                target_id=job.id,
                detail={
                    "dataset_id": job.dataset_id,
                    "mode": "learning",
                    "status": "completed",
                    "job_id": job.id,
                    "entry_count": len(entry_ids),
                },
            )
            return self._job_dict(job)

    def process_learning_jobs(self, actor_user_id: str | None = None) -> list[dict[str, Any]]:
        with self.store.session() as db:
            query = select(LearningJob.id).where(LearningJob.status.in_(["queued", "running"]))
            if actor_user_id is not None:
                query = query.where(LearningJob.user_id == actor_user_id)
            job_ids = list(db.scalars(query.order_by(LearningJob.created_at.asc())))
        results: list[dict[str, Any]] = []
        for job_id in job_ids:
            processed = self._process_one(job_id)
            if processed is not None:
                results.append(processed)
        return results

    # ---------------------------------------------------------- explicit saves
    def preview_save(
        self,
        actor_user_id: str,
        *,
        project_id: str,
        dataset_id: str,
        kind: str,
        text: str,
        fact_key: str | None = None,
        source_chunk_id: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        kind = (kind or "").strip().lower()
        if kind not in ENTRY_KINDS:
            raise ValidationError("memory kind must be decision, preference, event, task or fact")
        clean = (text or "").strip()
        if not clean:
            raise ValidationError("memory text must not be empty")
        if len(clean) > 2000:
            raise ValidationError("memory text is limited to 2000 characters")
        reject_prohibited_secrets(clean)
        clean_fact_key = (fact_key or "").strip() or None
        if clean_fact_key and len(clean_fact_key) > 120:
            raise ValidationError("fact_key is limited to 120 characters")
        moment = _now(now)
        self.permissions.authorize(actor_user_id, dataset_id, "write")
        source_document_id: str | None = None
        source_chunk: str | None = None
        source_version: int | None = None
        if source_chunk_id:
            mapping = self.documents.resolve_chunk(actor_user_id, source_chunk_id)
            if mapping["dataset_id"] != dataset_id:
                raise ForbiddenError("source chunk is outside the selected dataset")
            source_document_id = mapping["document_id"]
            source_chunk = mapping["id"]
            source_version = mapping["version"]
        with self.store.session() as db:
            self._actor(db, actor_user_id)
            project = db.get(Project, project_id)
            if project is None:
                raise NotFoundError("project not found")
            dataset = db.get(Dataset, dataset_id)
            if dataset is None or dataset.project_id != project.id:
                raise ForbiddenError("dataset is outside the requested project")
            existing: list[MemoryEntry] = []
            if clean_fact_key:
                existing = list(
                    db.scalars(
                        select(MemoryEntry)
                        .where(
                            MemoryEntry.project_id == project.id,
                            MemoryEntry.fact_key == clean_fact_key,
                            MemoryEntry.status == "current",
                        )
                        .order_by(MemoryEntry.created_at.asc())
                    )
                )
            preview = MemorySavePreview(
                id=new_id(),
                user_id=actor_user_id,
                project_id=project.id,
                dataset_id=dataset.id,
                kind=kind,
                text=clean,
                fact_key=clean_fact_key,
                source_chunk_id=source_chunk,
                source_version=source_version,
                status="pending",
                entry_id=None,
                created_at=moment,
                expires_at=moment + timedelta(minutes=PREVIEW_TTL_MINUTES),
                decided_at=None,
            )
            db.add(preview)
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="memory_save.preview",
                target_type="memory_save_preview",
                target_id=preview.id,
                detail={"dataset_id": dataset.id, "kind": kind, "status": "pending"},
            )
            db.flush()
            payload = self._preview_dict(
                preview,
                project_name=project.name,
                dataset_name=dataset.display_name,
                is_private=bool(dataset.is_private),
                existing=existing,
            )
            payload["source_document_id"] = source_document_id
            return payload

    def confirm_save(
        self,
        actor_user_id: str,
        preview_id: str,
        *,
        supersedes_id: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        moment = _now(now)
        with self.store.session() as db:
            self._actor(db, actor_user_id)
            preview = db.get(MemorySavePreview, preview_id)
            if preview is None:
                raise NotFoundError("memory save preview not found")
            if preview.user_id != actor_user_id:
                raise ForbiddenError("memory save preview belongs to another user")
            if preview.status == "confirmed":
                entry = db.get(MemoryEntry, preview.entry_id) if preview.entry_id else None
                if entry is not None:
                    return {
                        "entry": self._entry_dict(entry),
                        "document_id": entry.source_document_id,
                        "duplicate": True,
                        "conflict_detected": entry.status == "disputed",
                        "superseded_ids": [],
                    }
                raise ConflictError("preview already confirmed")
            if preview.status != "pending":
                raise ConflictError("preview is cancelled or expired; nothing was written")
            if preview.expires_at <= moment:
                preview.status = "expired"
                preview.decided_at = moment
                record_audit(
                    db,
                    actor_user_id=actor_user_id,
                    action="memory_save.expired",
                    target_type="memory_save_preview",
                    target_id=preview.id,
                    detail={"dataset_id": preview.dataset_id, "status": "expired"},
                )
                raise ConflictError("preview expired; nothing was written")
            dataset = db.get(Dataset, preview.dataset_id)
            project = db.get(Project, preview.project_id)
            if dataset is None or project is None or dataset.project_id != project.id:
                raise ForbiddenError("destination dataset is unavailable")
            existing: list[MemoryEntry] = []
            if preview.fact_key:
                existing = list(
                    db.scalars(
                        select(MemoryEntry)
                        .where(
                            MemoryEntry.project_id == preview.project_id,
                            MemoryEntry.fact_key == preview.fact_key,
                            MemoryEntry.status == "current",
                        )
                        .order_by(MemoryEntry.created_at.asc())
                    )
                )
            current_texts = [item.text for item in existing]
            classification = classify_conflict(
                current_texts, preview.text, supersedes=bool(supersedes_id)
            )
            if classification == "duplicate":
                duplicate = next(
                    item
                    for item in existing
                    if _normalize_text(item.text) == _normalize_text(preview.text)
                )
                preview.status = "confirmed"
                preview.entry_id = duplicate.id
                preview.decided_at = moment
                record_audit(
                    db,
                    actor_user_id=actor_user_id,
                    action="memory_save.confirmed",
                    target_type="memory_save_preview",
                    target_id=preview.id,
                    detail={
                        "dataset_id": preview.dataset_id,
                        "kind": preview.kind,
                        "status": "duplicate",
                        "entry_count": 0,
                    },
                )
                return {
                    "entry": self._entry_dict(duplicate),
                    "document_id": duplicate.source_document_id,
                    "duplicate": True,
                    "conflict_detected": duplicate.status == "disputed",
                    "superseded_ids": [],
                }
            target: MemoryEntry | None = None
            if supersedes_id:
                target = db.get(MemoryEntry, supersedes_id)
                if (
                    target is None
                    or target.project_id != preview.project_id
                    or (preview.fact_key and target.fact_key != preview.fact_key)
                ):
                    raise ValidationError("supersedes_id is not a conflicting memory entry")
                if target.status != "current":
                    raise ConflictError("only a current memory entry can be superseded")
            preview_text = preview.text
            preview_kind = preview.kind
            preview_fact_key = preview.fact_key
            preview_dataset = preview.dataset_id
            preview_project = preview.project_id
            preview_source_chunk = preview.source_chunk_id
            preview_source_version = preview.source_version
            conflict_ids = [item.id for item in existing] if classification == "disputed" else []

        self.permissions.authorize(actor_user_id, preview_dataset, "write")
        original_document_id: str | None = None
        if preview_source_chunk:
            try:
                mapping = self.documents.resolve_chunk(actor_user_id, preview_source_chunk)
                original_document_id = mapping["document_id"]
                preview_source_version = mapping["version"]
            except Exception:
                original_document_id = None
        title = f"Memory: {preview_text[:40]}"
        submission = self.documents.import_document(
            actor_user_id,
            preview_dataset,
            filename=f"memory-{preview_id}.txt",
            media_type="text/note",
            text=preview_text,
            title=title,
            data_class="L2",
        )
        document_id = submission.document["id"]
        if submission.job["stage"] == "queued":
            self.documents.process_job(submission.job["id"])
        chunk_id: str | None = None
        version_number: int | None = preview_source_version
        try:
            detail = self.documents.get_document(actor_user_id, document_id)
            versions = detail.get("versions") or []
            if versions:
                current_version = versions[-1]
                chunks = current_version.get("chunks") or []
                if chunks:
                    chunk_id = chunks[0]["id"]
                    version_number = preview_source_version or current_version.get(
                        "version", version_number
                    )
        except Exception:
            chunk_id = None

        with self.store.session() as db:
            preview = db.get(MemorySavePreview, preview_id)
            if preview is None or preview.status != "pending":
                raise ConflictError("preview was already decided")
            entry_id = new_id()
            new_status = "current"
            if classification == "disputed":
                new_status = "disputed"
            if target is not None:
                target_row = db.get(MemoryEntry, target.id)
                if target_row is None:
                    raise NotFoundError("superseded entry not found")
                target_row.status = "superseded"
                target_row.superseded_by_id = entry_id
                target_row.updated_at = moment
            entry = MemoryEntry(
                id=entry_id,
                user_id=actor_user_id,
                project_id=preview_project,
                dataset_id=preview_dataset,
                kind=preview_kind,
                text=preview_text,
                status=new_status,
                fact_key=preview_fact_key,
                supersedes_id=target.id if target is not None else None,
                superseded_by_id=None,
                conflict_with_ids=conflict_ids,
                origin="explicit_save",
                source_document_id=original_document_id or document_id,
                source_chunk_id=preview_source_chunk or chunk_id,
                source_version=version_number,
                source_learning_job_id=None,
                confirmed_by=actor_user_id,
                created_at=moment,
                updated_at=moment,
            )
            db.add(entry)
            preview.status = "confirmed"
            preview.entry_id = entry_id
            preview.decided_at = moment
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="memory_entry.created",
                target_type="memory_entry",
                target_id=entry_id,
                detail={
                    "dataset_id": preview_dataset,
                    "kind": preview_kind,
                    "origin": "explicit_save",
                    "status": new_status,
                    "conflict_state": classification,
                    "entry_count": 1,
                },
            )
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="memory_save.confirmed",
                target_type="memory_save_preview",
                target_id=preview.id,
                detail={
                    "dataset_id": preview_dataset,
                    "kind": preview_kind,
                    "status": new_status,
                    "entry_count": 1,
                },
            )
            db.flush()
            payload = self._entry_dict(entry)
        return {
            "entry": payload,
            "document_id": document_id,
            "duplicate": False,
            "conflict_detected": new_status == "disputed",
            "superseded_ids": [target.id] if target is not None else [],
            "classification": classification,
        }

    def cancel_save(
        self, actor_user_id: str, preview_id: str, *, now: datetime | None = None
    ) -> dict[str, Any]:
        moment = _now(now)
        with self.store.session() as db:
            self._actor(db, actor_user_id)
            preview = db.get(MemorySavePreview, preview_id)
            if preview is None:
                raise NotFoundError("memory save preview not found")
            if preview.user_id != actor_user_id:
                raise ForbiddenError("memory save preview belongs to another user")
            if preview.status == "confirmed":
                raise ConflictError("confirmed preview cannot be cancelled")
            if preview.status == "pending":
                preview.status = "cancelled"
                preview.decided_at = moment
                record_audit(
                    db,
                    actor_user_id=actor_user_id,
                    action="memory_save.cancelled",
                    target_type="memory_save_preview",
                    target_id=preview.id,
                    detail={"dataset_id": preview.dataset_id, "status": "cancelled"},
                )
            project = db.get(Project, preview.project_id)
            dataset = db.get(Dataset, preview.dataset_id)
            db.flush()
            return self._preview_dict(
                preview,
                project_name=project.name if project else "",
                dataset_name=dataset.display_name if dataset else "",
                is_private=bool(dataset.is_private) if dataset else True,
            )

    # --------------------------------------------------- reads, conflicts, reindex
    def list_entries(
        self, actor_user_id: str, *, project_id: str | None = None
    ) -> list[dict[str, Any]]:
        with self.store.session() as db:
            self._actor(db, actor_user_id)
            query = select(MemoryEntry)
            if project_id:
                query = query.where(MemoryEntry.project_id == project_id)
            rows = list(db.scalars(query.order_by(MemoryEntry.created_at.desc())))
            projects = {item.id: item.name for item in db.scalars(select(Project))}
            datasets = {item.id: item.display_name for item in db.scalars(select(Dataset))}
            result: list[dict[str, Any]] = []
            for entry in rows:
                if not self._can_read_entry(db, actor_user_id, entry):
                    continue
                result.append(
                    self._entry_dict(
                        entry,
                        project_name=projects.get(entry.project_id),
                        dataset_name=datasets.get(entry.dataset_id),
                    )
                )
            return result

    def list_conflicts(
        self, actor_user_id: str, *, project_id: str | None = None
    ) -> list[dict[str, Any]]:
        entries = self.list_entries(actor_user_id, project_id=project_id)
        groups: dict[str, list[dict[str, Any]]] = {}
        for entry in entries:
            key = entry.get("fact_key")
            if not key:
                continue
            groups.setdefault(key, []).append(entry)
        conflicts: list[dict[str, Any]] = []
        for fact_key, items in sorted(groups.items()):
            statuses = [item["status"] for item in items]
            if len(items) < 2 and all(status == "current" for status in statuses):
                continue
            ordered = sorted(items, key=lambda item: item.get("created_at") or "")
            conflicts.append(
                {
                    "fact_key": fact_key,
                    "project_id": ordered[0]["project_id"],
                    "entries": ordered,
                    "statuses": {
                        "current": statuses.count("current"),
                        "superseded": statuses.count("superseded"),
                        "disputed": statuses.count("disputed"),
                    },
                    "has_dispute": "disputed" in statuses,
                }
            )
        return conflicts

    def reindex_memory(self, actor_user_id: str, project_id: str) -> dict[str, Any]:
        """Reconcile conflict state without deleting or silently overwriting any entry."""

        now = _now()
        with self.store.session() as db:
            actor = self._actor(db, actor_user_id)
            project = db.get(Project, project_id)
            if project is None:
                raise NotFoundError("project not found")
            datasets = list(db.scalars(select(Dataset).where(Dataset.project_id == project_id)))
            if not actor.is_owner and project.owner_user_id != actor_user_id:
                allowed = False
                for dataset in datasets:
                    try:
                        self.permissions.authorize(actor_user_id, dataset.id, "read")
                        allowed = True
                        break
                    except ForbiddenError:
                        continue
                if not allowed:
                    raise ForbiddenError("no authorized access to this project")
            entries = list(
                db.scalars(
                    select(MemoryEntry)
                    .where(MemoryEntry.project_id == project_id)
                    .order_by(MemoryEntry.created_at.asc())
                )
            )
            by_key: dict[str, list[MemoryEntry]] = {}
            for entry in entries:
                if entry.fact_key:
                    by_key.setdefault(entry.fact_key, []).append(entry)
            changed = 0
            conflicts = 0
            for group in by_key.values():
                current = [item for item in group if item.status == "current"]
                distinct = {_normalize_text(item.text) for item in current}
                if len(current) > 1 and len(distinct) > 1:
                    keeper = current[0]
                    for extra in current[1:]:
                        extra.status = "disputed"
                        extra.conflict_with_ids = [keeper.id]
                        extra.updated_at = now
                        changed += 1
                    conflicts += 1
                if len(group) > 1 or any(item.status != "current" for item in group):
                    conflicts += 1 if not (len(current) > 1 and len(distinct) > 1) else 0
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="memory.reindexed",
                target_type="project",
                target_id=project_id,
                detail={
                    "status": "completed",
                    "entry_count": len(entries),
                    "conflict_state": "preserved",
                },
            )
            return {
                "project_id": project_id,
                "entries": len(entries),
                "conflicts": conflicts,
                "changed": changed,
                "preserved": True,
            }

    def feedback_states(self, actor_user_id: str) -> list[dict[str, Any]]:
        with self.store.session() as db:
            self._actor(db, actor_user_id)
            rows = db.execute(
                select(AnswerFeedback, AnswerRecord)
                .join(AnswerRecord, AnswerFeedback.answer_id == AnswerRecord.id)
                .where(AnswerFeedback.user_id == actor_user_id)
                .order_by(AnswerFeedback.created_at.desc())
                .limit(50)
            ).all()
            return [
                {
                    "answer_id": feedback.answer_id,
                    "rating": feedback.rating,
                    "route": record.route,
                    "dataset_id": record.dataset_id,
                    "created_at": _iso(feedback.created_at),
                }
                for feedback, record in rows
            ]

    def list_learning_jobs(self, actor_user_id: str) -> list[dict[str, Any]]:
        with self.store.session() as db:
            self._actor(db, actor_user_id)
            jobs = list(
                db.scalars(
                    select(LearningJob)
                    .where(LearningJob.user_id == actor_user_id)
                    .order_by(LearningJob.created_at.desc())
                )
            )
            return [self._job_dict(job) for job in jobs]

    def overview(
        self,
        actor_user_id: str,
        *,
        project_id: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        consent = self.get_consent(actor_user_id)
        sessions = self.list_sessions(actor_user_id, project_id=project_id, now=now)
        entries = self.list_entries(actor_user_id, project_id=project_id)
        conflicts = self.list_conflicts(actor_user_id, project_id=project_id)
        jobs = self.list_learning_jobs(actor_user_id)
        feedback = self.feedback_states(actor_user_id)
        return {
            "settings": consent,
            "sessions": sessions,
            "entries": entries,
            "conflicts": conflicts,
            "learning_jobs": jobs,
            "feedback": feedback,
            "counts": {
                "sessions": len(sessions),
                "entries": len(entries),
                "conflicts": len(conflicts),
                "learning_jobs": len(jobs),
                "feedback": len(feedback),
            },
        }


__all__ = [
    "ENTRY_KINDS",
    "MEMORY_MODES",
    "MODE_SCOPE_LABELS",
    "PREVIEW_TTL_MINUTES",
    "STANDARD_TTL_HOURS",
    "MemoryService",
    "classify_conflict",
]
