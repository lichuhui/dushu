"""A43 automatic daily/weekly backup scheduling and low-write maintenance window."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.backup import BackupFailure, BackupService
from app.backup_maintenance import MaintenanceGate
from app.errors import BackupMaintenanceError
from app.main import create_app
from app.runtime import LaunchConfig
from app.tasks import TaskService

TOKEN = "backup-schedule-launch-token-2026"


def test_scheduled_backup_pauses_new_tasks_and_dedupes_within_a_day(
    store, owner, project, tmp_path, monkeypatch
):
    uid = owner["user"].id
    service = BackupService(store, backup_dir=tmp_path / "backups")
    assert service.schedule_status(uid)["enabled"] is False
    assert service.run_scheduled_backup(uid)["reason"] == "disabled"

    schedule = service.update_schedule(uid, enabled=True, daily_time_utc="03:00", weekly_day=6)
    assert schedule["enabled"] is True
    assert schedule["daily_time_utc"] == "03:00"

    original_build = service._build_archive
    observed: list[bool] = []

    def build_with_probe(kind, created_at):
        gate = MaintenanceGate(store.data_dir)
        observed.append(gate.is_active())
        with pytest.raises(BackupMaintenanceError):
            TaskService(store).create_draft(
                uid,
                project_id=project.id,
                text="备份窗口内不应创建任务",
                idempotency_key="during-backup",
            )
        return original_build(kind, created_at)

    monkeypatch.setattr(service, "_build_archive", build_with_probe)
    monday = datetime(2026, 12, 21, 4, 0, 0)
    result = service.run_scheduled_backup(uid, now=monday)
    assert result["skipped"] is False
    assert result["kind"] == "daily"
    assert result["backup"]["status"] == "completed"
    assert result["backup"]["protected"] is True
    assert observed == [True]
    assert MaintenanceGate(store.data_dir).is_active() is False

    # Writes resume after the snapshot; the same day is not backed up twice.
    draft = TaskService(store).create_draft(
        uid,
        project_id=project.id,
        text="备份结束后创建任务",
        idempotency_key="after-backup",
    )
    assert draft["status"] in {"pending_confirmation", "needs_clarification"}
    again = service.run_scheduled_backup(uid, now=monday)
    assert again["skipped"] is True and again["reason"] == "already_completed_today"

    # Sunday triggers the weekly snapshot once, even if a daily already exists.
    sunday = datetime(2026, 12, 20, 5, 0, 0)
    service.create_backup(uid, kind="daily", now=sunday)
    weekly = service.run_scheduled_backup(uid, now=sunday)
    assert weekly["skipped"] is False and weekly["kind"] == "weekly"
    assert service.run_scheduled_backup(uid, now=sunday)["reason"] == "already_completed_today"

    status = service.schedule_status(uid)
    assert status["latest_daily"]["kind"] == "daily"
    assert status["latest_weekly"]["kind"] == "weekly"
    assert status["maintenance"] is None


def test_scheduled_backup_failure_releases_gate_alerts_and_never_claims_protected(
    store, owner, tmp_path
):
    uid = owner["user"].id
    broken = tmp_path / "not-a-directory"
    broken.write_text("blocks backup dir", encoding="utf-8")
    failing = BackupService(store, backup_dir=broken)
    failing.update_schedule(uid, enabled=True, daily_time_utc="03:00", weekly_day=6)
    moment = datetime(2026, 12, 22, 4, 0, 0)
    with pytest.raises(BackupFailure):
        failing.run_scheduled_backup(uid, now=moment)
    assert MaintenanceGate(store.data_dir).is_active() is False
    status = failing.schedule_status(uid)
    assert status["latest_failure"] is not None
    assert status["latest_failure"]["status"] == "failed"
    assert status["latest_failure"]["protected"] is False
    assert status["alert"] is not None

    # Retrying with a healthy destination succeeds on the same day.
    healthy = BackupService(store, backup_dir=tmp_path / "backups")
    retried = healthy.run_scheduled_backup(uid, now=moment)
    assert retried["skipped"] is False
    assert retried["backup"]["protected"] is True


def test_backup_schedule_api_can_be_configured_and_run(tmp_path):
    data_dir = tmp_path / "schedule-api"
    data_dir.mkdir()
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(create_app(LaunchConfig(token=TOKEN, data_dir=data_dir))) as client:
        init = client.post(
            "/onboarding/initialize",
            headers=headers,
            json={
                "owner_email": "owner@dushu.test",
                "owner_password": "Owner-passphrase-2026!",
                "display_name": "所有者",
            },
        )
        assert init.status_code == 200
        login = client.post(
            "/account/login",
            headers=headers,
            json={"email": "owner@dushu.test", "password": "Owner-passphrase-2026!"},
        ).json()
        session = login["session_token"]
        session_headers = {**headers, "X-Dushu-Session": session}

        initial = client.get("/backups/schedule", headers=session_headers)
        assert initial.status_code == 200
        assert initial.json()["enabled"] is False
        assert initial.json()["maintenance"] is None

        updated = client.patch(
            "/backups/schedule",
            headers=headers,
            json={
                "session_token": session,
                "enabled": True,
                "daily_time_utc": "02:30",
                "weekly_day": 6,
            },
        )
        assert updated.status_code == 200
        assert updated.json()["enabled"] is True
        assert updated.json()["daily_time_utc"] == "02:30"

        ran = client.post(
            "/backups/schedule/run",
            headers=headers,
            json={"session_token": session},
        )
        assert ran.status_code == 200
        body = ran.json()
        assert body["skipped"] is False
        assert body["backup"]["protected"] is True
        after = client.get("/backups/schedule", headers=session_headers).json()
        assert after["maintenance"] is None
        assert after["latest_daily"] is not None or after["latest_weekly"] is not None
