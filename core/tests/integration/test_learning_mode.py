"""Learning mode jobs survive restart and never duplicate output (Step 07)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import create_app
from app.memory import MemoryService
from app.models import LearningJob, MemoryEntry, utcnow
from app.runtime import LaunchConfig
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def test_learning_job_output_is_durable_and_restart_idempotent(store, owner, project, dataset):
    service = MemoryService(store)
    uid = owner["user"].id
    service.set_learning_consent(uid, True)
    session = service.create_session(
        uid, project_id=project.id, dataset_id=dataset.id, mode="learning"
    )
    service.record_exchange(
        uid,
        session["id"],
        question="预算调整了多少",
        answer="预算调整为 38 万元",
        citation_ids=["chunk-1"],
    )
    job = service.end_session(uid, session["id"])["learning_job"]
    # Simulate a crash while the job was running before any output was written.
    with store.session() as db:
        row = db.get(LearningJob, job["id"])
        row.status = "running"
        row.attempts = 1
        row.updated_at = utcnow()
    assert service.recover_learning_jobs() == 1
    processed = service.process_learning_jobs(uid)
    assert len(processed) == 1
    assert processed[0]["status"] == "completed"
    assert len(processed[0]["output_memory_ids"]) == 1
    first_output = processed[0]["output_memory_ids"][0]

    entries = service.list_entries(uid)
    assert len(entries) == 1
    assert entries[0]["id"] == first_output
    assert entries[0]["origin"] == "learning"
    assert entries[0]["source_learning_job_id"] == job["id"]
    assert entries[0]["status"] == "current"
    assert "预算调整为 38 万元" in entries[0]["text"]

    # Crash again after output was recorded: recovery must finish without a duplicate row.
    with store.session() as db:
        row = db.get(LearningJob, job["id"])
        row.status = "running"
        row.updated_at = utcnow()
    assert service.recover_learning_jobs() == 1
    again = service.process_learning_jobs(uid)
    assert len(again) == 1
    assert again[0]["status"] == "completed"
    assert again[0]["output_memory_ids"] == [first_output]
    assert service._process_one(job["id"])["status"] == "completed"
    with store.session() as db:
        rows = list(db.scalars(select(MemoryEntry)))
        assert len(rows) == 1

    # Completed jobs are terminal for repeated processing calls.
    assert service.process_learning_jobs(uid) == []
    assert len(service.list_entries(uid)) == 1


def test_consent_withdrawn_before_processing_prevents_learning_output(
    store, owner, project, dataset
):
    service = MemoryService(store)
    uid = owner["user"].id
    service.set_learning_consent(uid, True)
    session = service.create_session(
        uid, project_id=project.id, dataset_id=dataset.id, mode="learning"
    )
    service.record_exchange(uid, session["id"], question="问题", answer="回答")
    job = service.end_session(uid, session["id"])["learning_job"]
    with store.session() as db:
        row = db.get(LearningJob, job["id"])
        row.status = "queued"
        row.updated_at = utcnow()
    service.set_learning_consent(uid, False)
    assert service.process_learning_jobs(uid) == []
    with store.session() as db:
        row = db.get(LearningJob, job["id"])
        assert row.status == "cancelled"
        assert list(db.scalars(select(MemoryEntry))) == []


def test_http_memory_mode_consent_and_preview_flow(tmp_path):
    data_dir = tmp_path / "memory-e2e"
    data_dir.mkdir()
    launch_token = "step07-e2e-launch-token-0123456789abcdef"
    launch = {"Authorization": f"Bearer {launch_token}"}
    app = create_app(LaunchConfig(token=launch_token, data_dir=data_dir))
    with TestClient(app) as client:
        init = client.post(
            "/onboarding/initialize",
            headers=launch,
            json={
                "owner_email": OWNER_EMAIL,
                "owner_password": OWNER_PASSWORD,
                "display_name": "所有者",
                "storage_mode": "local",
                "backup_dir": str(tmp_path / "backup"),
                "model_dir": str(tmp_path / "models"),
                "log_dir": str(tmp_path / "logs"),
            },
        )
        assert init.status_code == 200, init.text
        session_token = client.post(
            "/account/login",
            headers=launch,
            json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
        ).json()["session_token"]
        headers = {**launch, "X-Dushu-Session": session_token}
        project = client.post(
            "/projects", headers=launch, json={"session_token": session_token, "name": "星图"}
        ).json()
        dataset = client.post(
            f"/projects/{project['id']}/datasets",
            headers=launch,
            json={"session_token": session_token, "display_name": "项目记录"},
        ).json()
        note = client.post(
            f"/datasets/{dataset['id']}/notes",
            headers=launch,
            json={
                "session_token": session_token,
                "title": "预算",
                "text": "星图项目预算为 18 万元。",
                "data_class": "L1",
            },
        )
        assert note.status_code == 200, note.text

        blocked = client.post(
            "/memory/sessions",
            headers=launch,
            json={
                "session_token": session_token,
                "project_id": project["id"],
                "dataset_id": dataset["id"],
                "mode": "learning",
            },
        )
        assert blocked.status_code == 403
        assert blocked.json()["error"]["code"] == "consent_required"

        consent = client.post(
            "/memory/settings/consent",
            headers=launch,
            json={"session_token": session_token, "consent": True},
        )
        assert consent.status_code == 200 and consent.json()["learning_consent"] is True

        temporary = client.post(
            "/memory/sessions",
            headers=launch,
            json={
                "session_token": session_token,
                "project_id": project["id"],
                "dataset_id": dataset["id"],
                "mode": "temporary",
            },
        ).json()
        answer = client.post(
            "/chat/answer",
            headers=launch,
            json={
                "session_token": session_token,
                "project_id": project["id"],
                "dataset_id": dataset["id"],
                "query": "星图项目预算是多少",
                "memory_session_id": temporary["id"],
            },
        )
        assert answer.status_code == 200, answer.text
        exchange = answer.json()["memory_exchange"]
        assert exchange["persisted"] is False and exchange["reason"] == "temporary_mode"
        detail = client.get(f"/memory/sessions/{temporary['id']}", headers=headers).json()
        assert detail["messages"] == []

        preview = client.post(
            "/memory/save-preview",
            headers=launch,
            json={
                "session_token": session_token,
                "project_id": project["id"],
                "dataset_id": dataset["id"],
                "kind": "decision",
                "text": "星图项目预算锁定为 18 万元",
                "fact_key": "star.budget",
            },
        )
        assert preview.status_code == 200, preview.text
        payload = preview.json()
        assert payload["destination"]["dataset_name"] == "项目记录"
        assert payload["destination"]["project_name"] == "星图"
        assert payload["text"] == "星图项目预算锁定为 18 万元"
        cancelled = client.post(
            f"/memory/previews/{payload['preview_id']}/cancel",
            headers=launch,
            json={"session_token": session_token},
        )
        assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
        entries = client.get("/memory/entries", headers=headers).json()["entries"]
        assert entries == []
