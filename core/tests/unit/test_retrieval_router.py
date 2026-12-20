"""Retrieval routing and explicit scope enforcement (Step 06)."""

from __future__ import annotations

import pytest

from app.documents import DocumentService
from app.errors import ForbiddenError, ValidationError
from app.retrieval import (
    RETRIEVAL_ROUTES,
    RetrievalService,
    resolve_scope,
    route_query,
    tokenize,
)
from tests.conftest import make_member


@pytest.mark.parametrize(
    ("query", "mode", "expected"),
    [
        ('查找 "初始模型输入预算"', "standard", "lexical"),
        ("预算", "standard", "chunk"),
        ("初始模型输入预算口径", "standard", "hybrid"),
        ("预算与索引状态的关系", "standard", "graph"),
        ("2026-11-18 的评审结论", "standard", "temporal"),
        ("之前版本的预算口径是什么", "standard", "temporal"),
        ("极光项目有哪些已确认决定", "standard", "broad"),
        ("任意问题", "fast", "lexical"),
        ("任意问题", "deep", "graph"),
        ("任意问题", "temporal", "temporal"),
        ("任意问题", "broad", "broad"),
    ],
)
def test_router_selects_deterministic_route(query, mode, expected):
    route = route_query(query, mode)
    assert route == expected
    assert route in RETRIEVAL_ROUTES


def test_empty_query_is_rejected():
    with pytest.raises(ValidationError):
        route_query("   ")


def test_tokenize_handles_chinese_bigrams_and_ascii_terms():
    tokens = tokenize("极光项目 12,000 tokens 预算口径")
    assert "极光" in tokens and "预算" in tokens
    assert "tokens" in tokens
    assert "12000" in tokens or "12" in tokens


def test_scope_requires_explicit_project_and_authorized_datasets(store, owner, project, dataset):
    uid = owner["user"].id
    with pytest.raises(ValidationError):
        resolve_scope(store, uid, None, [dataset.id])
    with pytest.raises(ValidationError):
        resolve_scope(store, uid, project.id, [])
    scope = resolve_scope(store, uid, project.id, [dataset.id], session_mode="fast")
    assert scope.dataset_ids == (dataset.id,) and scope.session_mode == "fast"
    with pytest.raises(ValidationError):
        resolve_scope(store, uid, project.id, [dataset.id], session_mode="unbounded")

    other_project = store.session()
    del other_project
    member = make_member(store, uid, "outsider@dushu.test", "外部成员")
    with pytest.raises(ForbiddenError):
        resolve_scope(store, member["user"].id, project.id, [dataset.id])
    # A dataset from another project cannot be smuggled into the scope.
    other = (
        __import__("app.permissions", fromlist=["PermissionService"])
        .PermissionService(store)
        .create_project(uid, "另一个项目")
    )
    with pytest.raises(ForbiddenError):
        resolve_scope(store, uid, other.id, [dataset.id])


def test_search_isolates_datasets_and_excludes_incomplete_documents(
    store, owner, project, dataset, tmp_path
):
    uid = owner["user"].id
    permissions = __import__("app.permissions", fromlist=["PermissionService"]).PermissionService(
        store
    )
    other_dataset = permissions.create_dataset(
        uid, project_id=project.id, display_name="另一数据集"
    )
    documents = DocumentService(store, data_dir=tmp_path / "space-data")
    first = documents.import_document(
        uid,
        dataset.id,
        filename="alpha.md",
        media_type="text/markdown",
        text="极光项目初始模型输入预算为 12,000 tokens。\n\n验收问题集共 300 条。",
    )
    documents.import_document(
        uid,
        other_dataset.id,
        filename="other.md",
        media_type="text/markdown",
        text="另一数据集记录:极光项目预算只属于另一个隔离空间。",
    )
    documents.import_document(
        uid,
        dataset.id,
        filename="pending.md",
        media_type="text/markdown",
        text="极光项目尚未完成的导入资料不应被检索。",
    )
    # Only the first document is processed; the pending one remains queued/incomplete.
    documents.process_job(first.job["id"])
    retrieval = RetrievalService(store, data_dir=tmp_path / "space-data")
    scope = resolve_scope(store, uid, project.id, [dataset.id])
    result = retrieval.search(scope, "极光项目初始模型输入预算")
    assert result["route"] in RETRIEVAL_ROUTES
    assert result["evidence"]
    assert all(block["dataset_id"] == dataset.id for block in result["evidence"])
    assert all(block["document_id"] == first.document["id"] for block in result["evidence"])
    assert all("另一数据集" not in block["text"] for block in result["evidence"])
    assert all("尚未完成" not in block["text"] for block in result["evidence"])
    # Incomplete work is visible as a degraded state, never presented as a complete graph.
    assert result["degraded"] is True
    assert result["degraded_reason"] == "index_incomplete"
    assert result["degraded_label"]
    assert "原文检索" in result["degraded_label"]
