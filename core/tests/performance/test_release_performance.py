"""Release performance and capacity evidence (Step 12e).

All fixtures are generated in disposable pytest directories. Thresholds come
from the Final Release Acceptance Standard in plans/dushu-plan-01.md:
- core-ready cold start P95 <= 10 s over at least 20 runs;
- single-user retrieval/context P95 <= 3 s with 100,000 chunks;
- five-member concurrent retrieval P95 <= 5 s while one background import job is active;
- standard-session answer persistence P95 <= 500 ms.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import queue
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from sqlalchemy import insert

from app import auth
from app.models import AnswerRecord, Document, DocumentChunk, DocumentVersion, new_id
from app.permissions import PermissionService
from app.retrieval import RetrievalService, resolve_scope
from app.storage import MetadataStore, record_audit

CORE_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = Path(__file__).resolve().parents[3]
METRICS_DIR = PROJECT_ROOT / "artifacts" / "verification" / "Performance"
OWNER_EMAIL = "perf-owner@dushu.test"
OWNER_PASSWORD = "Perf-owner-passphrase-2026!"
MEMBER_PASSWORD = "Perf-member-passphrase-2026!"
LAUNCH_TOKEN = "perf-launch-token-0123456789abcdefghij"
DOCUMENT_COUNT = 100
CHUNKS_PER_DOCUMENT = 1000
TARGET_PHRASE = "极光预算专用检索目标"
WARM_QUERY_COUNT = 20
CONCURRENCY_MEMBERS = 5
CONCURRENCY_ROUNDS = 6
SESSION_WRITE_SAMPLES = 20


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1))
    return round(ordered[index], 4)


def summarize(values: list[float]) -> dict[str, float]:
    return {
        "count": len(values),
        "p50_seconds": round(statistics.median(values), 4),
        "p95_seconds": percentile(values, 0.95),
        "max_seconds": round(max(values), 4),
    }


def environment_record() -> dict[str, object]:
    uname = platform.uname()
    return {
        "os": uname.system,
        "os_release": uname.release,
        "os_version": uname.version,
        "machine": uname.machine,
        "processor": uname.processor,
        "cpu_count": os.cpu_count(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
    }


def write_metrics(name: str, payload: dict[str, object]) -> None:
    METRICS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now().isoformat(),
        "environment": environment_record(),
        "python_executable": sys.executable,
        **payload,
    }
    (METRICS_DIR / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _read_handshake(process: subprocess.Popen[str], timeout: float = 30.0) -> dict:
    lines: queue.Queue[str] = queue.Queue()

    def pump() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            lines.put(line)

    threading.Thread(target=pump, daemon=True).start()
    return json.loads(lines.get(timeout=timeout))


def _spawn_core(data_dir: Path) -> subprocess.Popen[str]:
    env = dict(os.environ)
    env.update(
        {
            "DUSHU_LAUNCH_TOKEN": LAUNCH_TOKEN,
            "DUSHU_DATA_DIR": str(data_dir),
            "DUSHU_PORT": "0",
            "PYTHONPATH": str(CORE_ROOT),
            "PYTHONUNBUFFERED": "1",
        }
    )
    return subprocess.Popen(
        [sys.executable, "-m", "app"],
        cwd=str(CORE_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def test_cold_start_p95_within_10_seconds(tmp_path):
    samples: list[float] = []
    for run in range(20):
        data_dir = tmp_path / f"cold-{run}"
        data_dir.mkdir(parents=True, exist_ok=True)
        started = time.perf_counter()
        process = _spawn_core(data_dir)
        try:
            handshake = _read_handshake(process)
            elapsed = time.perf_counter() - started
            assert handshake["event"] == "ready"
            samples.append(elapsed)
        finally:
            process.terminate()
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=30)
    summary = summarize(samples)
    write_metrics(
        "cold-start.json",
        {
            "fixture": "fresh disposable data directory per run",
            "thresholds": {"core_ready_cold_start_p95_seconds": 10.0},
            "samples_seconds": [round(value, 4) for value in samples],
            "summary": summary,
            "ok": summary["p95_seconds"] <= 10.0,
        },
    )
    assert summary["p95_seconds"] <= 10.0, summary


def _seed_capacity_fixture(store: MetadataStore, tmp_path: Path, owner_id: str, dataset_id: str):
    data_dir = tmp_path / "data"
    documents: list[dict[str, object]] = []
    versions: list[dict[str, object]] = []
    chunks: list[dict[str, object]] = []
    now = datetime.now()
    target_chunks = 0
    for doc_index in range(DOCUMENT_COUNT):
        document_id = f"perf-doc-{doc_index:04d}-0000-0000-0000-000000000000"
        version_id = f"perf-ver-{doc_index:04d}-0000-0000-0000-000000000000"
        parts: list[str] = []
        for chunk_index in range(CHUNKS_PER_DOCUMENT):
            if doc_index % 20 == 0 and chunk_index < 10:
                parts.append(f"{TARGET_PHRASE} 编号{doc_index}-{chunk_index}")
                target_chunks += 1
            else:
                parts.append(
                    f"常规流程规范 质量安全协作 交付归档版本说明 文档{doc_index} 段{chunk_index}"
                )
        text = "\n".join(parts)
        raw = text.encode("utf-8")
        relative_path = f"documents/{dataset_id}/{document_id}/v1/doc-{doc_index}.txt"
        target = data_dir / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        content_hash = hashlib.sha256(raw).hexdigest()
        documents.append(
            {
                "id": document_id,
                "dataset_id": dataset_id,
                "owner_user_id": owner_id,
                "title": f"容量测试文档 {doc_index}",
                "original_filename": f"doc-{doc_index}.txt",
                "media_type": "text/plain",
                "data_class": "L2",
                "current_version": 1,
                "current_hash": content_hash,
                "status": "ready",
                "created_at": now,
                "updated_at": now,
            }
        )
        versions.append(
            {
                "id": version_id,
                "document_id": document_id,
                "version": 1,
                "content_hash": content_hash,
                "original_filename": f"doc-{doc_index}.txt",
                "media_type": "text/plain",
                "data_class": "L2",
                "relative_path": relative_path,
                "byte_size": len(raw),
                "created_by": owner_id,
                "created_at": now,
            }
        )
        offset = 0
        for chunk_index, part in enumerate(parts):
            end = offset + len(part)
            chunks.append(
                {
                    "id": f"{doc_index:04d}{chunk_index:06d}-0000-0000-0000-000000000000",
                    "document_id": document_id,
                    "version_id": version_id,
                    "version": 1,
                    "chunk_index": chunk_index,
                    "start_offset": offset,
                    "end_offset": end,
                    "page_start": None,
                    "page_end": None,
                    "text_hash": hashlib.sha256(part.encode("utf-8")).hexdigest(),
                    "cognee_data_id": None,
                    "created_at": now,
                }
            )
            offset = end + 1
    with store.session() as db:
        db.execute(insert(Document), documents)
        db.execute(insert(DocumentVersion), versions)
        for start in range(0, len(chunks), 5000):
            db.execute(insert(DocumentChunk), chunks[start : start + 5000])
    return len(chunks), target_chunks


def test_capacity_100k_retrieval_concurrency_and_session_write(tmp_path):
    store = MetadataStore(data_dir=tmp_path / "data")
    try:
        owner = auth.bootstrap_owner(
            store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="性能所有者"
        )
        permissions = PermissionService(store)
        project = permissions.create_project(owner.id, "性能项目")
        dataset = permissions.create_dataset(
            owner.id, project_id=project.id, display_name="容量资料"
        )
        chunk_count, target_chunks = _seed_capacity_fixture(store, tmp_path, owner.id, dataset.id)
        assert chunk_count == DOCUMENT_COUNT * CHUNKS_PER_DOCUMENT

        member_ids = [owner.id]
        for index in range(1, CONCURRENCY_MEMBERS):
            member = auth.create_member(
                store,
                actor_user_id=owner.id,
                email=f"perf-member-{index}@dushu.test",
                password=MEMBER_PASSWORD,
                display_name=f"性能成员{index}",
            )
            permissions.grant(owner.id, dataset.id, member.id, role_template="read_only")
            member_ids.append(member.id)

        # A queued background import must not block existing-data retrieval.
        from app.documents import DocumentService

        document_service = DocumentService(store, data_dir=tmp_path / "data")
        background = document_service.import_document(
            owner.id,
            dataset.id,
            filename="background.txt",
            media_type="text/plain",
            text="后台导入流程正在处理新的容量资料",
        )
        assert background.job["stage"] == "queued"

        retrieval = RetrievalService(store, data_dir=tmp_path / "data")
        owner_scope = resolve_scope(store, owner.id, project.id, [dataset.id])
        first_result = retrieval.search(
            owner_scope, TARGET_PHRASE, route="lexical", limit=10, context_tokens=1200
        )
        assert first_result["evidence"]
        assert TARGET_PHRASE in first_result["evidence"][0]["text"]
        assert first_result["degraded"] is True
        assert first_result["degraded_reason"] == "index_incomplete"
        assert first_result["active_import_jobs"]

        single_samples: list[float] = []
        for _ in range(WARM_QUERY_COUNT):
            started = time.perf_counter()
            result = retrieval.search(
                owner_scope, TARGET_PHRASE, route="lexical", limit=10, context_tokens=1200
            )
            single_samples.append(time.perf_counter() - started)
            assert result["evidence"]
            assert TARGET_PHRASE in result["evidence"][0]["text"]

        concurrent_samples: list[float] = []
        errors: list[str] = []
        barrier = threading.Barrier(CONCURRENCY_MEMBERS)
        scopes = [
            resolve_scope(store, actor_id, project.id, [dataset.id]) for actor_id in member_ids
        ]

        def worker(scope, samples: list[float]) -> None:
            service = RetrievalService(store, data_dir=tmp_path / "data")
            try:
                barrier.wait(timeout=30)
                started = time.perf_counter()
                result = service.search(
                    scope, TARGET_PHRASE, route="lexical", limit=10, context_tokens=1200
                )
                elapsed = time.perf_counter() - started
                if not result["evidence"]:
                    errors.append(f"empty evidence for {scope.actor_user_id}")
                samples.append(elapsed)
            except Exception as exc:  # pragma: no cover - surfaced via assertion
                errors.append(str(exc))

        for _ in range(CONCURRENCY_ROUNDS):
            round_samples: list[float] = []
            threads = [
                threading.Thread(target=worker, args=(scope, round_samples)) for scope in scopes
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=60)
            assert not errors, errors
            assert len(round_samples) == CONCURRENCY_MEMBERS
            concurrent_samples.extend(round_samples)

        session_samples: list[float] = []
        for index in range(SESSION_WRITE_SAMPLES):
            answer_id = new_id()
            started = time.perf_counter()
            with store.session() as db:
                db.add(
                    AnswerRecord(
                        id=answer_id,
                        user_id=owner.id,
                        project_id=project.id,
                        dataset_id=dataset.id,
                        query_hash=hashlib.sha256(f"perf-query-{index}".encode()).hexdigest(),
                        route="lexical",
                        degraded=True,
                        citation_ids=[],
                    )
                )
                record_audit(
                    db,
                    actor_user_id=owner.id,
                    action="answer.generated",
                    target_type="answer",
                    target_id=answer_id,
                    detail={
                        "dataset_id": dataset.id,
                        "route": "lexical",
                        "status": "ok",
                        "evidence_count": 0,
                        "authorized": True,
                    },
                )
            session_samples.append(time.perf_counter() - started)

        single_summary = summarize(single_samples)
        concurrent_summary = summarize(concurrent_samples)
        session_summary = summarize(session_samples)
        write_metrics(
            "capacity.json",
            {
                "fixture_version": "dushu-release-perf-v1",
                "documents": DOCUMENT_COUNT,
                "chunks": chunk_count,
                "target_chunks": target_chunks,
                "members": CONCURRENCY_MEMBERS,
                "background_import_stage": background.job["stage"],
                "thresholds": {
                    "single_user_retrieval_p95_seconds": 3.0,
                    "concurrent_retrieval_p95_seconds": 5.0,
                    "session_write_p95_seconds": 0.5,
                },
                "single_user_retrieval": single_summary,
                "concurrent_retrieval": concurrent_summary,
                "session_write": session_summary,
                "single_user_samples_seconds": [round(value, 4) for value in single_samples],
                "concurrent_samples_seconds": [round(value, 4) for value in concurrent_samples],
                "session_write_samples_seconds": [round(value, 4) for value in session_samples],
                "ok": (
                    single_summary["p95_seconds"] <= 3.0
                    and concurrent_summary["p95_seconds"] <= 5.0
                    and session_summary["p95_seconds"] <= 0.5
                ),
            },
        )
        assert single_summary["p95_seconds"] <= 3.0, single_summary
        assert concurrent_summary["p95_seconds"] <= 5.0, concurrent_summary
        assert session_summary["p95_seconds"] <= 0.5, session_summary
    finally:
        store.close()
