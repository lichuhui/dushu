"""Memory modes and standard-QA 72h TTL cleanup (Step 07)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.errors import ConsentRequiredError, ValidationError
from app.memory import STANDARD_TTL_HOURS, MemoryService
from app.models import MemorySession, SessionMessage, utcnow


def _message_count(store, session_id: str) -> int:
    with store.session() as db:
        return len(
            list(
                db.scalars(
                    select(SessionMessage.id).where(SessionMessage.memory_session_id == session_id)
                )
            )
        )


def test_temporary_mode_does_not_persist_exchanges_or_leave_messages(
    store, owner, project, dataset
):
    service = MemoryService(store)
    uid = owner["user"].id
    session = service.create_session(
        uid, project_id=project.id, dataset_id=dataset.id, mode="temporary"
    )
    assert session["mode"] == "temporary"
    assert "不写会话记忆" in session["scope_label"]
    result = service.record_exchange(
        uid,
        session["id"],
        question="临时问题",
        answer="临时回答",
        citation_ids=["chunk-1"],
    )
    assert result["persisted"] is False
    assert result["reason"] == "temporary_mode"
    assert _message_count(store, session["id"]) == 0
    detail = service.get_session_detail(uid, session["id"])
    assert detail["messages"] == []
    ended = service.end_session(uid, session["id"])
    assert ended["session"]["status"] == "ended"
    assert ended["learning_job"] is None
    assert service.list_entries(uid) == []


def test_standard_qa_expires_after_72_hours_and_purges_messages(store, owner, project, dataset):
    service = MemoryService(store)
    uid = owner["user"].id
    moment = utcnow()
    session = service.create_session(
        uid,
        project_id=project.id,
        dataset_id=dataset.id,
        mode="standard",
        now=moment,
    )
    assert STANDARD_TTL_HOURS == 72
    assert session["expires_at"] is not None
    recorded = service.record_exchange(
        uid,
        session["id"],
        question="标准问题",
        answer="标准回答",
        citation_ids=["chunk-a"],
        now=moment,
    )
    assert recorded["persisted"] is True
    assert _message_count(store, session["id"]) == 2

    before = service.cleanup_expired(now=moment + timedelta(hours=71, minutes=59))
    assert before == {"expired_sessions": 0, "purged_messages": 0}
    assert _message_count(store, session["id"]) == 2

    after = service.cleanup_expired(now=moment + timedelta(hours=72, seconds=1))
    assert after == {"expired_sessions": 1, "purged_messages": 2}
    assert _message_count(store, session["id"]) == 0
    with store.session() as db:
        row = db.get(MemorySession, session["id"])
        assert row.status == "expired"
    detail = service.get_session_detail(uid, session["id"])
    assert detail["status"] == "expired"
    assert detail["messages"] == []
    assert service.list_entries(uid) == []


def test_invalid_mode_rejected_and_learning_requires_prior_consent(store, owner, project, dataset):
    service = MemoryService(store)
    uid = owner["user"].id
    with pytest.raises(ValidationError):
        service.create_session(uid, project_id=project.id, dataset_id=dataset.id, mode="forever")
    with pytest.raises(ConsentRequiredError):
        service.create_session(uid, project_id=project.id, dataset_id=dataset.id, mode="learning")
    sessions = service.list_sessions(uid)
    assert sessions == []
    assert service.get_consent(uid)["learning_consent"] is False


def test_learning_session_end_queues_one_idempotent_job(store, owner, project, dataset):
    service = MemoryService(store)
    uid = owner["user"].id
    service.set_learning_consent(uid, True)
    session = service.create_session(
        uid, project_id=project.id, dataset_id=dataset.id, mode="learning"
    )
    assert "学习模式" in session["scope_label"]
    service.record_exchange(
        uid,
        session["id"],
        question="学习问题",
        answer="学习回答",
        citation_ids=[],
    )
    first = service.end_session(uid, session["id"])
    assert first["session"]["status"] == "ended"
    assert first["learning_job"]["status"] == "queued"
    job_id = first["learning_job"]["id"]
    second = service.end_session(uid, session["id"])
    assert second["learning_job"]["id"] == job_id
    jobs = service.list_learning_jobs(uid)
    assert [job["id"] for job in jobs] == [job_id]
    # Learning sessions are not TTL-expired like standard QA.
    assert session["expires_at"] is None
    assert service.cleanup_expired(now=utcnow() + timedelta(days=30))["expired_sessions"] == 0
