"""Durable import job stages, bounded retry, cancellation, serialization and restart recovery."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.documents import DocumentService
from app.errors import ConflictError, ForbiddenError, JobTerminalError
from app.models import ImportJob, Project

TEXT = "第一段项目资料。\n\n第二段项目资料,包含足够多的内容用于来源映射测试。\n"


class FakeAdapter:
    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.fail_remember_times = 0
        self.fail_improve_times = 0
        self.forbidden = False
        self.remember_successes = 0

    async def provision_dataset(self, actor_user_id: str, dataset_id: str) -> str:
        self.calls.append(("provision", actor_user_id, dataset_id))
        return "cognee-dataset-id"

    async def remember(self, actor_user_id, dataset_id, data, *, session_id=None):
        self.calls.append(("remember", actor_user_id, dataset_id, data["source_id"], session_id))
        if self.forbidden:
            raise ForbiddenError("write permission revoked")
        if self.fail_remember_times > 0:
            self.fail_remember_times -= 1
            raise TimeoutError("backend timed out")
        self.remember_successes += 1
        return SimpleNamespace(id=f"data-{self.remember_successes}")

    async def improve(self, actor_user_id: str, dataset_id: str) -> str:
        self.calls.append(("improve", actor_user_id, dataset_id))
        if self.fail_improve_times > 0:
            self.fail_improve_times -= 1
            raise ConnectionError("improve offline")
        return "improved"


def _service(store, tmp_path, adapter=None) -> DocumentService:
    return DocumentService(store, adapter=adapter, data_dir=tmp_path / "space-data")


def _submit(service: DocumentService, uid: str, dataset_id: str, text: str = TEXT):
    return service.import_document(
        uid,
        dataset_id,
        filename="note.md",
        media_type="text/markdown",
        text=text,
    )


def test_pipeline_persists_all_stages_and_calls_adapter_with_real_ids(
    store, owner, project, dataset, tmp_path
):
    adapter = FakeAdapter()
    service = _service(store, tmp_path, adapter)
    uid = owner["user"].id
    submission = _submit(service, uid, dataset.id)
    job_id = submission.job["id"]
    assert submission.job["stage"] == "queued"

    outcome = service.process_job(job_id)
    assert outcome == "ready"
    job = service.get_job(uid, job_id)
    assert job["stage"] == "ready"
    assert job["error_category"] is None
    assert job["attempts"] == 1
    stages = [entry["stage"] for entry in job["stages"]]
    for stage in ("queued", "parsing", "graph_building", "vectorizing", "ready"):
        assert stage in stages
    assert stages.index("parsing") < stages.index("graph_building") < stages.index("vectorizing")

    # Adapter receives explicit application user and dataset IDs and the real version ID.
    provision_calls = [call for call in adapter.calls if call[0] == "provision"]
    remember_calls = [call for call in adapter.calls if call[0] == "remember"]
    improve_calls = [call for call in adapter.calls if call[0] == "improve"]
    assert provision_calls[0][1] == uid and provision_calls[0][2] == dataset.id
    assert remember_calls[0][1] == uid and remember_calls[0][2] == dataset.id
    assert remember_calls[0][3] == submission.version["id"]
    assert improve_calls == [("improve", uid, dataset.id)]

    detail = service.get_document(uid, submission.document["id"])
    assert detail["status"] == "ready"
    chunks = detail["versions"][0]["chunks"]
    assert chunks and all(chunk["cognee_data_id"] == "data-1" for chunk in chunks)


def test_transient_remember_failure_retries_with_bounded_budget(
    store, owner, project, dataset, tmp_path
):
    adapter = FakeAdapter()
    adapter.fail_remember_times = 1
    service = _service(store, tmp_path, adapter)
    uid = owner["user"].id
    submission = _submit(service, uid, dataset.id)
    job_id = submission.job["id"]
    assert service.process_job(job_id) == "failed"
    failed = service.get_job(uid, job_id)
    assert failed["stage"] == "failed"
    assert failed["error_category"] == "backend_unavailable"
    assert failed["retryable"] is True
    assert failed["attempts"] == 1
    assert service.get_document(uid, submission.document["id"])["status"] == "failed"

    assert service.process_pending() == [job_id]
    ready = service.get_job(uid, job_id)
    assert ready["stage"] == "ready"
    assert ready["attempts"] == 2
    assert ready["error_category"] is None
    assert adapter.remember_successes == 1


def test_retry_after_improve_failure_does_not_duplicate_remember(
    store, owner, project, dataset, tmp_path
):
    adapter = FakeAdapter()
    adapter.fail_improve_times = 1
    service = _service(store, tmp_path, adapter)
    uid = owner["user"].id
    submission = _submit(service, uid, dataset.id)
    job_id = submission.job["id"]
    assert service.process_job(job_id) == "failed"
    failed = service.get_job(uid, job_id)
    assert failed["stage"] == "failed" and failed["retryable"] is True
    assert failed["cognee_data_id"] == "data-1"

    service.process_pending()
    ready = service.get_job(uid, job_id)
    assert ready["stage"] == "ready"
    remember_calls = [call for call in adapter.calls if call[0] == "remember"]
    improve_calls = [call for call in adapter.calls if call[0] == "improve"]
    assert len(remember_calls) == 1
    assert len(improve_calls) == 2


def test_persistent_transient_failure_becomes_terminal_after_max_attempts(
    store, owner, project, dataset, tmp_path
):
    adapter = FakeAdapter()
    adapter.fail_remember_times = 99
    service = _service(store, tmp_path, adapter)
    uid = owner["user"].id
    submission = _submit(service, uid, dataset.id)
    job_id = submission.job["id"]
    processed = service.process_pending()
    assert job_id in processed
    job = service.get_job(uid, job_id)
    assert job["stage"] == "failed"
    assert job["retryable"] is False
    assert job["attempts"] == 3
    assert service.process_pending() == []
    # Attempt budget is bounded; no fourth automatic attempt happens.
    assert job["attempts"] <= job["max_attempts"]


def test_permission_failure_is_terminal_and_cannot_be_retried(
    store, owner, project, dataset, tmp_path
):
    adapter = FakeAdapter()
    adapter.forbidden = True
    service = _service(store, tmp_path, adapter)
    uid = owner["user"].id
    submission = _submit(service, uid, dataset.id)
    job_id = submission.job["id"]
    assert service.process_job(job_id) == "failed"
    job = service.get_job(uid, job_id)
    assert job["error_category"] == "permission_denied"
    assert job["retryable"] is False
    assert job["attempts"] == 1
    with pytest.raises(JobTerminalError):
        service.retry_job(uid, job_id)
    assert service.process_pending() == []


def test_corrupted_original_after_submission_fails_closed_and_is_terminal(
    store, owner, project, dataset, tmp_path
):
    service = _service(store, tmp_path)
    uid = owner["user"].id
    submission = _submit(service, uid, dataset.id)
    path = tmp_path / "space-data" / submission.version["relative_path"]
    path.write_bytes(b"tampered bytes")
    assert service.process_job(submission.job["id"]) == "failed"
    job = service.get_job(uid, submission.job["id"])
    assert job["error_category"] == "source_integrity_failed"
    assert job["retryable"] is False
    with pytest.raises(JobTerminalError):
        service.retry_job(uid, submission.job["id"])
    assert service.get_document(uid, submission.document["id"])["status"] == "failed"


def test_cancel_is_idempotent_and_skipped_by_pipeline(store, owner, project, dataset, tmp_path):
    service = _service(store, tmp_path)
    uid = owner["user"].id
    submission = _submit(service, uid, dataset.id)
    job_id = submission.job["id"]
    cancelled = service.cancel_job(uid, job_id)
    assert cancelled["stage"] == "cancelled"
    assert service.cancel_job(uid, job_id)["stage"] == "cancelled"
    assert service.process_pending() == []
    assert service.get_job(uid, job_id)["stage"] == "cancelled"
    with pytest.raises(ConflictError):
        service.retry_job(uid, job_id)

    manual_retry = _submit(service, uid, dataset.id, text="另一份资料内容")
    service.process_pending()
    with pytest.raises(ConflictError):
        service.cancel_job(uid, manual_retry.job["id"])


def test_per_dataset_graph_work_is_serialized_and_restart_recovers(
    store, owner, project, dataset, tmp_path
):
    service = _service(store, tmp_path)
    uid = owner["user"].id
    first = _submit(service, uid, dataset.id, text="第一份串行资料")
    second = _submit(service, uid, dataset.id, text="第二份串行资料")
    first_job_id = first.job["id"]
    second_job_id = second.job["id"]

    # Simulate the first job being mid-graph-build while the second asks to run.
    with store.session() as db:
        job = db.get(ImportJob, first_job_id)
        job.stage = "graph_building"
    assert service.process_job(second_job_id) == "deferred"
    assert service.get_job(uid, second_job_id)["stage"] == "queued"

    # Restart recovery turns in-flight work back into queued resumable work.
    assert service.recover_interrupted_jobs() >= 1
    with store.session() as db:
        job = db.get(ImportJob, first_job_id)
        assert job.stage == "queued"
    processed = service.process_pending()
    assert set(processed) == {first_job_id, second_job_id}
    assert service.get_job(uid, first_job_id)["stage"] == "ready"
    assert service.get_job(uid, second_job_id)["stage"] == "ready"

    # A recreated service resumes after a simulated crash mid-stage.
    third = _submit(service, uid, dataset.id, text="第三份重启恢复资料")
    with store.session() as db:
        job = db.get(ImportJob, third.job["id"])
        job.stage = "parsing"
        project_row = db.get(Project, project.id)
        assert project_row is not None
    restarted = _service(store, tmp_path)
    assert restarted.recover_interrupted_jobs() == 1
    restarted.process_pending()
    assert restarted.get_job(uid, third.job["id"])["stage"] == "ready"
