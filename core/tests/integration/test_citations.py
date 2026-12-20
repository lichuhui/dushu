"""Cited answers: exact source backing, refusal, metadata-only records and feedback (Step 06)."""

from __future__ import annotations

import hashlib

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.answers import REFUSAL_TEXT, AnswerService
from app.documents import DocumentService
from app.main import create_app
from app.models import AnswerFeedback, AnswerRecord
from app.runtime import LaunchConfig
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD

ALPHA = (
    "极光项目初始模型输入预算为 12,000 tokens。\n\n"
    "检索与回答生成分离: 先取证据, 再由应用生成答案并附引用。\n\n"
    "首版只在 Windows 11 x64 上交付。"
)
BETA = (
    "第二次评审确认: 12,000 是合计口径, 证据预算为 6,500 tokens。\n\n"
    "索引未完成时允许原文检索降级, 但不得显示为完整图谱结果。"
)


def _seed(store, tmp_path, uid, dataset_id):
    documents = DocumentService(store, data_dir=tmp_path / "space-data")
    first = documents.import_document(
        uid, dataset_id, filename="alpha.md", media_type="text/markdown", text=ALPHA
    )
    second = documents.import_document(
        uid, dataset_id, filename="beta.txt", media_type="text/plain", text=BETA
    )
    documents.process_pending()
    return documents, first, second


def test_answer_claims_are_exactly_backed_by_cited_chunk_offsets(
    store, owner, project, dataset, tmp_path
):
    uid = owner["user"].id
    documents, _first, _second = _seed(store, tmp_path, uid, dataset.id)
    service = AnswerService(store, data_dir=tmp_path / "space-data")
    result = service.answer(
        uid,
        project_id=project.id,
        dataset_ids=[dataset.id],
        query="极光项目初始模型输入预算是什么",
    )
    assert result["refused"] is False
    assert result["claims"]
    assert result["route"] in ("lexical", "chunk", "hybrid", "graph", "temporal", "broad")
    assert result["scope"] == {
        "project_id": project.id,
        "dataset_ids": [dataset.id],
        "session_mode": "standard",
    }
    sources_by_name = {"alpha.md": ALPHA, "beta.txt": BETA}
    for claim in result["claims"]:
        assert claim["supported"] is True
        assert claim["citation_ids"]
        for citation in claim["citations"]:
            chunk = documents.resolve_chunk(uid, citation["chunk_id"])
            source = documents.read_chunk_source(uid, citation["chunk_id"])
            assert citation["quote"] == source
            assert citation["start_offset"] == chunk["start_offset"]
            assert citation["end_offset"] == chunk["end_offset"]
            text = sources_by_name[citation["original_filename"]]
            assert source == text[chunk["start_offset"] : chunk["end_offset"]]
            assert claim["quote"] in source
            assert citation["content_hash"] == chunk["content_hash"]
            assert citation["text_hash"] == chunk["text_hash"]
            assert citation["source_id"] == chunk["document_id"]

    # Broad/temporal route keeps superseded material visible as history risk;
    # current facts still win.
    temporal = service.answer(
        uid,
        project_id=project.id,
        dataset_ids=[dataset.id],
        query="2026-11-18 评审确认的预算口径",
        session_mode="temporal",
    )
    assert temporal["route"] == "temporal"
    assert temporal["refused"] is False
    assert any(
        "6,500" in claim["quote"] or "合计口径" in claim["quote"] for claim in temporal["claims"]
    )


def test_unanswerable_question_returns_canonical_refusal_with_no_citations(
    store, owner, project, dataset, tmp_path
):
    uid = owner["user"].id
    _seed(store, tmp_path, uid, dataset.id)
    service = AnswerService(store, data_dir=tmp_path / "space-data")
    result = service.answer(
        uid,
        project_id=project.id,
        dataset_ids=[dataset.id],
        query="火星基地的氧气供应计划是什么",
    )
    assert result["refused"] is True
    assert result["text"] == REFUSAL_TEXT
    assert result["refusal"] == REFUSAL_TEXT
    assert result["claims"] == []
    assert result["citations"] == []
    assert result["evidence_ids"] == []


def test_answer_records_are_metadata_only_and_feedback_does_not_mutate_facts(
    store, owner, project, dataset, tmp_path
):
    uid = owner["user"].id
    _seed(store, tmp_path, uid, dataset.id)
    service = AnswerService(store, data_dir=tmp_path / "space-data")
    query = "极光项目初始模型输入预算是什么"
    first = service.answer(uid, project_id=project.id, dataset_ids=[dataset.id], query=query)
    with store.session() as db:
        record = db.get(AnswerRecord, first["answer_id"])
        assert record is not None
        assert record.query_hash == hashlib.sha256(query.strip().encode()).hexdigest()
        columns = set(record.__dict__)
        assert not any("answer_text" in key or "query_text" in key for key in columns)
        dumped = {key: value for key, value in record.__dict__.items() if not key.startswith("_")}
        assert query not in str(dumped)
        assert first["text"] not in str(dumped)

    useful = service.submit_feedback(uid, first["answer_id"], "useful")
    wrong = service.submit_feedback(uid, first["answer_id"], "wrong")
    assert useful["recorded"] is True and wrong["rating"] == "wrong"
    assert wrong["mutated_answer"] is False and wrong["mutated_ranking"] is False
    with store.session() as db:
        rows = list(
            db.scalars(select(AnswerFeedback).where(AnswerFeedback.answer_id == first["answer_id"]))
        )
        assert len(rows) == 1 and rows[0].rating == "wrong"

    second = service.answer(uid, project_id=project.id, dataset_ids=[dataset.id], query=query)
    assert [claim["quote"] for claim in second["claims"]] == [
        claim["quote"] for claim in first["claims"]
    ]
    assert second["citations"] == first["citations"]


def test_http_answer_feedback_and_unscoped_rejection(tmp_path):
    data_dir = tmp_path / "e2e-data"
    data_dir.mkdir()
    launch_token = "step06-e2e-launch-token-0123456789abcdef"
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
        session = client.post(
            "/account/login",
            headers=launch,
            json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
        ).json()["session_token"]
        auth = {**launch, "X-Dushu-Session": session}
        project = client.post(
            "/projects", headers=launch, json={"session_token": session, "name": "极光"}
        ).json()
        dataset = client.post(
            f"/projects/{project['id']}/datasets",
            headers=launch,
            json={"session_token": session, "display_name": "资料"},
        ).json()
        note = client.post(
            f"/datasets/{dataset['id']}/notes",
            headers=launch,
            json={
                "session_token": session,
                "title": "预算",
                "text": "极光项目初始模型输入预算为 12,000 tokens。",
                "data_class": "L1",
            },
        )
        assert note.status_code == 200, note.text
        answer = client.post(
            "/chat/answer",
            headers=launch,
            json={
                "session_token": session,
                "project_id": project["id"],
                "dataset_id": dataset["id"],
                "query": "极光项目初始模型输入预算是什么",
            },
        )
        assert answer.status_code == 200, answer.text
        payload = answer.json()
        assert payload["refused"] is False and payload["citations"]
        feedback = client.post(
            f"/answers/{payload['answer_id']}/feedback",
            headers=launch,
            json={"session_token": session, "rating": "stale"},
        )
        assert feedback.status_code == 200 and feedback.json()["rating"] == "stale"
        unscoped = client.post(
            "/chat/answer",
            headers=launch,
            json={
                "session_token": session,
                "project_id": project["id"],
                "query": "任意问题",
            },
        )
        assert unscoped.status_code == 422
        assert unscoped.json()["error"]["code"] == "validation_error"
        assert (
            client.get(f"/projects/{project['id']}/continuation", headers=auth).json()["has_state"]
            is False
        )
        assert client.get("/projects").status_code == 401
