"""Graph-incomplete and active-import degradation is explicit and falls back to text retrieval."""

from __future__ import annotations

from types import SimpleNamespace

from app.documents import DocumentService
from app.retrieval import RetrievalService, resolve_scope


class FailingRecallAdapter:
    async def recall(self, actor_user_id, dataset_id, query_text):
        raise ConnectionError("index backend offline")


class RecallAdapter:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    async def recall(self, actor_user_id, dataset_id, query_text):
        self.calls.append((actor_user_id, dataset_id, query_text))
        return self.payload


def _seed_ready(store, owner, dataset, tmp_path):
    documents = DocumentService(store, data_dir=tmp_path / "space-data")
    submission = documents.import_document(
        owner["user"].id,
        dataset.id,
        filename="alpha.md",
        media_type="text/markdown",
        text="极光项目初始模型输入预算为 12,000 tokens。\n\n索引未完成时必须明确显示降级。",
    )
    documents.process_pending()
    return documents, submission


def test_graph_route_without_adapter_is_explicitly_degraded_but_still_answers(
    store, owner, project, dataset, tmp_path
):
    _seed_ready(store, owner, dataset, tmp_path)
    uid = owner["user"].id
    retrieval = RetrievalService(store, data_dir=tmp_path / "space-data")
    scope = resolve_scope(store, uid, project.id, [dataset.id], session_mode="standard")
    result = retrieval.search(scope, "极光项目预算与索引状态的关系")
    assert result["route"] == "graph"
    assert result["degraded"] is True
    assert result["degraded_reason"] == "graph_incomplete"
    assert result["degraded_label"] and "降级" in result["degraded_label"]
    assert "原文检索" in result["degraded_label"]
    assert result["evidence"], "text retrieval fallback must still return source evidence"
    assert all(block["status"] == "current" for block in result["evidence"])


def test_active_import_marks_degraded_but_ready_documents_remain_searchable(
    store, owner, project, dataset, tmp_path
):
    documents, ready = _seed_ready(store, owner, dataset, tmp_path)
    uid = owner["user"].id
    pending = documents.import_document(
        uid,
        dataset.id,
        filename="pending.md",
        media_type="text/markdown",
        text="极光项目正在导入的预算资料尚未完成。",
    )
    assert pending.job["stage"] == "queued"
    retrieval = RetrievalService(store, data_dir=tmp_path / "space-data")
    scope = resolve_scope(store, uid, project.id, [dataset.id])
    result = retrieval.search(scope, "极光项目初始模型输入预算")
    assert result["degraded"] is True
    assert result["degraded_reason"] == "index_incomplete"
    assert result["active_import_jobs"] == [pending.job["id"]]
    assert result["evidence"]
    assert all(block["document_id"] == ready.document["id"] for block in result["evidence"])


def test_adapter_recall_failure_degrades_and_backfills_evidence_on_success(
    store, owner, project, dataset, tmp_path
):
    _documents, submission = _seed_ready(store, owner, dataset, tmp_path)
    uid = owner["user"].id
    scope = resolve_scope(store, uid, project.id, [dataset.id], session_mode="deep")

    failing = RetrievalService(
        store, adapter=FailingRecallAdapter(), data_dir=tmp_path / "space-data"
    )
    degraded = failing.search(scope, "极光项目预算与索引状态的关系")
    assert degraded["degraded"] is True
    assert degraded["degraded_reason"] == "index_backend_unavailable"
    assert degraded["evidence"]

    chunk_id = degraded["evidence"][0]["chunk_id"]
    adapter = RecallAdapter([{"chunk_id": chunk_id}])
    working = RetrievalService(store, adapter=adapter, data_dir=tmp_path / "space-data")
    healthy = working.search(scope, "极光项目预算与索引状态的关系")
    assert adapter.calls and adapter.calls[0][0] == uid and adapter.calls[0][1] == dataset.id
    assert healthy["degraded"] is False
    assert healthy["evidence"][0]["chunk_id"] == chunk_id
    assert healthy["evidence"][0]["document_id"] == submission.document["id"]
    assert healthy["evidence"][0]["source_id"] == submission.document["id"]

    # Unknown text-only adapter result is backfilled through chunk search to a real source ID.
    text_adapter = RecallAdapter([SimpleNamespace(text="")])
    text_adapter.payload = [{"text": "极光项目初始模型输入预算为 12,000 tokens"}]
    backfilled = RetrievalService(
        store, adapter=text_adapter, data_dir=tmp_path / "space-data"
    ).search(scope, "极光项目预算与索引状态的关系")
    assert backfilled["evidence"]
    assert backfilled["evidence"][0]["chunk_id"] == chunk_id
    assert backfilled["evidence"][0]["source_id"] == submission.document["id"]
