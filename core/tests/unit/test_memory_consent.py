"""Learning consent, explicit-save safety and conflict classification accuracy (Step 07)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from sqlalchemy import select

from app.errors import ConflictError, ConsentRequiredError, SecretDetectedError
from app.memory import MemoryService, classify_conflict
from app.models import Document


def _fixture_path() -> Path:
    return Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "memory_conflicts.json"


def test_consent_grant_and_withdraw_increment_version_and_block_new_learning_sessions(
    store, owner, project, dataset
):
    service = MemoryService(store)
    uid = owner["user"].id
    initial = service.get_consent(uid)
    assert initial["learning_consent"] is False
    assert initial["consent_version"] == 0

    granted = service.set_learning_consent(uid, True)
    assert granted["learning_consent"] is True
    assert granted["consent_version"] == 1
    repeated = service.set_learning_consent(uid, True)
    assert repeated["consent_version"] == 1

    withdrawn = service.set_learning_consent(uid, False)
    assert withdrawn["learning_consent"] is False
    assert withdrawn["consent_version"] == 2
    with pytest.raises(ConsentRequiredError):
        service.create_session(uid, project_id=project.id, dataset_id=dataset.id, mode="learning")


def test_withdrawing_consent_cancels_queued_learning_job(store, owner, project, dataset):
    service = MemoryService(store)
    uid = owner["user"].id
    service.set_learning_consent(uid, True)
    session = service.create_session(
        uid, project_id=project.id, dataset_id=dataset.id, mode="learning"
    )
    service.record_exchange(uid, session["id"], question="问题", answer="回答")
    job = service.end_session(uid, session["id"])["learning_job"]
    assert job["status"] == "queued"

    withdrawn = service.set_learning_consent(uid, False)
    assert withdrawn["cancelled_jobs"] == [job["id"]]
    jobs = {item["id"]: item for item in service.list_learning_jobs(uid)}
    assert jobs[job["id"]]["status"] == "cancelled"
    assert jobs[job["id"]]["error_category"] == "consent_withdrawn"
    assert service.process_learning_jobs(uid) == []
    assert service.list_entries(uid) == []


def test_explicit_save_rejects_secret_and_cancel_writes_nothing(store, owner, project, dataset):
    service = MemoryService(store)
    uid = owner["user"].id
    with pytest.raises(SecretDetectedError):
        service.preview_save(
            uid,
            project_id=project.id,
            dataset_id=dataset.id,
            kind="fact",
            text="api_key=sk-1234567890abcdefghijklmnop",
        )
    preview = service.preview_save(
        uid,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="decision",
        text="项目预算为 38 万元",
        fact_key="project.budget",
    )
    assert preview["status"] == "pending"
    assert preview["destination"]["dataset_id"] == dataset.id
    cancelled = service.cancel_save(uid, preview["preview_id"])
    assert cancelled["status"] == "cancelled"
    assert cancelled["entry_id"] is None
    with pytest.raises(ConflictError):
        service.confirm_save(uid, preview["preview_id"])
    assert service.list_entries(uid) == []
    # Cancelling never creates a destination memory note document.
    with store.session() as db:
        assert list(db.scalars(select(Document))) == []


def test_conflict_fixture_is_registered_with_matching_hash_and_accuracy():
    root = Path(__file__).resolve().parents[3]
    fixture_path = _fixture_path()
    raw = fixture_path.read_bytes()
    manifest = json.loads((root / "tests" / "fixtures" / "manifest.json").read_text("utf-8"))
    entries = {item["id"]: item for item in manifest.get("conflict_fixtures", [])}
    entry = entries["fx-conflicts-001"]
    assert entry["bytes"] == len(raw)
    assert entry["sha256"] == hashlib.sha256(raw).hexdigest()

    data = json.loads(raw)
    cases = data["cases"]
    assert len(cases) >= 10
    correct = 0
    for case in cases:
        predicted = classify_conflict(
            case["existing"], case["incoming"], supersedes=case["supersedes"]
        )
        if predicted == case["expected"]:
            correct += 1
    accuracy = correct / len(cases)
    assert accuracy >= 0.90
    assert {case["expected"] for case in cases} == {"duplicate", "supersedes", "disputed", "new"}
