"""Continuous mixed-workload soak harness for Step 12e.

Run through scripts/soak-24h.ps1 (default 24 hours). Direct pytest runs skip
unless DUSHU_RUN_SOAK=1 so the normal unit/integration suite stays fast.
The workload exercises durable import, retrieval, delegation tasks, task
messages/idempotency and repeated store close/reopen recovery in a disposable
directory, then records integrity and duplicate checks in soak-result.json.
"""

from __future__ import annotations

import json
import os
import platform
import time
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select, text

from app import auth
from app.documents import DocumentService
from app.models import (
    AnswerRecord,
    Document,
    DocumentChunk,
    DocumentVersion,
    NotificationOutbox,
    Task,
    TaskMessage,
    TaskNotification,
    new_id,
)
from app.permissions import PermissionService
from app.retrieval import RetrievalService, resolve_scope
from app.storage import MetadataStore
from app.tasks import TaskService

PROJECT_ROOT = Path(__file__).resolve().parents[3]
OWNER_EMAIL = "soak-owner@dushu.test"
OWNER_PASSWORD = "Soak-owner-passphrase-2026!"
MEMBER_PASSWORD = "Soak-member-passphrase-2026!"
FULL_24H_SECONDS = 24 * 60 * 60


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    return float(raw) if raw else default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw else default


def _counts(store: MetadataStore) -> dict[str, int]:
    models = {
        "documents": Document,
        "document_versions": DocumentVersion,
        "document_chunks": DocumentChunk,
        "tasks": Task,
        "task_messages": TaskMessage,
        "task_notifications": TaskNotification,
        "notification_outbox": NotificationOutbox,
        "answer_records": AnswerRecord,
    }
    with store.session() as db:
        return {
            name: int(db.scalar(select(func.count()).select_from(model)) or 0)
            for name, model in models.items()
        }


def _integrity(store: MetadataStore) -> tuple[str, int, int]:
    with store.session() as db:
        integrity = str(db.execute(text("PRAGMA integrity_check")).scalar_one())
        duplicate_messages = int(
            db.execute(
                text(
                    "SELECT COUNT(*) FROM ("
                    "SELECT task_id, sender_user_id, idempotency_key, COUNT(*) AS c "
                    "FROM task_messages GROUP BY task_id, sender_user_id, idempotency_key "
                    "HAVING c > 1)"
                )
            ).scalar_one()
        )
        duplicate_notifications = int(
            db.execute(
                text(
                    "SELECT COUNT(*) FROM ("
                    "SELECT dedup_key, COUNT(*) AS c FROM task_notifications "
                    "GROUP BY dedup_key HAVING c > 1)"
                )
            ).scalar_one()
        )
    return integrity, duplicate_messages, duplicate_notifications


def test_mixed_workload_soak() -> None:
    if os.environ.get("DUSHU_RUN_SOAK") != "1":
        pytest.skip("run scripts/soak-24h.ps1 (or set DUSHU_RUN_SOAK=1) for the soak workload")

    duration_seconds = _env_float("DUSHU_SOAK_DURATION_SECONDS", float(FULL_24H_SECONDS))
    cycle_seconds = max(0.1, _env_float("DUSHU_SOAK_CYCLE_SECONDS", 30.0))
    import_every = max(1, _env_int("DUSHU_SOAK_IMPORT_EVERY_CYCLES", 20))
    restart_every = max(1, _env_int("DUSHU_SOAK_RESTART_EVERY_CYCLES", 60))
    require_full = os.environ.get("DUSHU_SOAK_REQUIRE_FULL", "1") == "1"
    output_dir = Path(os.environ.get("DUSHU_SOAK_OUTPUT", "artifacts/verification/Soak24h"))
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    run_id = new_id()
    data_dir = output_dir / f"data-{run_id}"
    data_dir.mkdir(parents=True, exist_ok=True)
    store = MetadataStore(data_dir=data_dir)
    started_at = datetime.now().isoformat()
    started_monotonic = time.monotonic()

    owner = auth.bootstrap_owner(
        store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者"
    )
    permissions = PermissionService(store)
    project = permissions.create_project(owner.id, "浸泡项目")
    dataset = permissions.create_dataset(owner.id, project_id=project.id, display_name="项目资料")
    member = auth.create_member(
        store,
        actor_user_id=owner.id,
        email="soak-member@dushu.test",
        password=MEMBER_PASSWORD,
        display_name="成员甲",
    )
    permissions.grant(owner.id, dataset.id, member.id, role_template="read_only")

    counters: dict[str, int] = {
        "cycles": 0,
        "imports": 0,
        "queries": 0,
        "tasks": 0,
        "messages": 0,
        "restarts": 0,
        "idempotent_replays": 0,
    }
    last_counts = _counts(store)

    try:
        deadline = started_monotonic + duration_seconds
        while time.monotonic() < deadline:
            cycle = counters["cycles"]
            documents = DocumentService(store, data_dir=data_dir)
            retrieval = RetrievalService(store, data_dir=data_dir)
            tasks = TaskService(store)

            if cycle % import_every == 0:
                body = (
                    f"浸泡工作负载 流程规范 数据完整 批次 {cycle} 标识 {run_id[:8]} "
                    "版本校验 来源追踪 权限一致"
                )
                submission = documents.import_document(
                    owner.id,
                    dataset.id,
                    filename=f"soak-{cycle}.txt",
                    media_type="text/plain",
                    text=body,
                )
                documents.process_pending(limit=10)
                ready = documents.get_document(owner.id, submission.document["id"])
                if ready["status"] != "ready":
                    raise AssertionError(f"soak import did not become ready: {ready['status']}")
                counters["imports"] += 1

            scope = resolve_scope(store, owner.id, project.id, [dataset.id])
            search = retrieval.search(
                scope,
                "浸泡工作负载 流程规范 数据完整",
                route="lexical",
                limit=5,
                context_tokens=600,
            )
            if not search["evidence"]:
                raise AssertionError(f"soak retrieval returned no evidence at cycle {cycle}")
            counters["queries"] += 1

            draft = tasks.create_draft(
                owner.id,
                project_id=project.id,
                text="请成员甲整理资料\n清单:\n- 提取要点",
                idempotency_key=f"soak-draft-{run_id}-{cycle}",
            )
            if draft["needs_clarification"]:
                raise AssertionError(f"soak draft unexpectedly ambiguous: {draft['ambiguities']}")
            confirmed = tasks.confirm_draft(
                owner.id,
                draft["id"],
                idempotency_key=f"soak-confirm-{run_id}-{cycle}",
                explicit_authorized=True,
            )
            task = confirmed["task"]
            started = tasks.perform_action(
                member.id,
                task["id"],
                action="start",
                idempotency_key=f"soak-start-{run_id}-{cycle}",
                expected_version=task["version"],
            )
            progress_key = f"soak-progress-{run_id}-{cycle}"
            tasks.perform_action(
                member.id,
                task["id"],
                action="progress",
                idempotency_key=progress_key,
                expected_version=started["task"]["version"],
                note="浸泡进度更新",
            )
            replay = tasks.perform_action(
                member.id,
                task["id"],
                action="progress",
                idempotency_key=progress_key,
                expected_version=started["task"]["version"],
                note="浸泡进度更新",
            )
            if not replay.get("idempotent_replay"):
                raise AssertionError("soak progress replay was not idempotent")
            message_key = f"soak-message-{run_id}-{cycle}"
            first_message = tasks.post_message(
                member.id,
                task["id"],
                content="浸泡消息内容",
                idempotency_key=message_key,
            )
            replay_message = tasks.post_message(
                member.id,
                task["id"],
                content="浸泡消息内容",
                idempotency_key=message_key,
            )
            if not replay_message.get("idempotent_replay"):
                raise AssertionError("soak message replay was not idempotent")
            if first_message["message"]["id"] != replay_message["message"]["id"]:
                raise AssertionError("soak message replay created a different message")
            counters["tasks"] += 1
            counters["messages"] += 2
            counters["idempotent_replays"] += 2
            counters["cycles"] += 1

            if counters["cycles"] % restart_every == 0:
                before = _counts(store)
                store.close()
                store = MetadataStore(data_dir=data_dir)
                after = _counts(store)
                if before != after:
                    raise AssertionError(f"soak counts changed across restart: {before} != {after}")
                DocumentService(store, data_dir=data_dir).recover_interrupted_jobs()
                TaskService(store).recover()
                DocumentService(store, data_dir=data_dir).process_pending(limit=50)
                reopened_tasks = TaskService(store)
                persisted = reopened_tasks.get_task(member.id, task["id"])
                if persisted["status"] != "in_progress":
                    raise AssertionError(
                        f"soak task state lost after restart: {persisted['status']}"
                    )
                if len(reopened_tasks.get_messages(member.id, task["id"])) != 2:
                    raise AssertionError("soak task messages duplicated or lost after restart")
                counters["restarts"] += 1
                last_counts = after
            else:
                last_counts = _counts(store)

            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(min(cycle_seconds, remaining))

        elapsed = time.monotonic() - started_monotonic
        final_counts = _counts(store)
        integrity, duplicate_messages, duplicate_notifications = _integrity(store)
        full_24h = elapsed >= FULL_24H_SECONDS
        ok = (
            integrity == "ok"
            and duplicate_messages == 0
            and duplicate_notifications == 0
            and counters["cycles"] > 0
            and counters["queries"] > 0
            and counters["tasks"] > 0
            and final_counts == last_counts
            and (not require_full or full_24h)
        )
        result = {
            "generated_at": datetime.now().isoformat(),
            "started_at": started_at,
            "run_id": run_id,
            "duration_requested_seconds": duration_seconds,
            "duration_elapsed_seconds": round(elapsed, 3),
            "cycle_seconds": cycle_seconds,
            "require_full_24h": require_full,
            "full_24h": full_24h,
            "counters": counters,
            "final_counts": final_counts,
            "integrity": {
                "sqlite_integrity_check": integrity,
                "duplicate_task_messages": duplicate_messages,
                "duplicate_task_notifications": duplicate_notifications,
            },
            "environment": {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "cpu_count": os.cpu_count(),
            },
            "ok": ok,
        }
        (output_dir / "soak-result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        assert ok, json.dumps(result, ensure_ascii=False)
    finally:
        store.close()
