"""Deterministic natural-language delegation parsing and ambiguity behavior (Step 09)."""

from __future__ import annotations

from datetime import datetime

from app.delegation import parse_delegation

NOW = datetime(2026, 12, 19, 9, 30, 0)
MEMBERS = [
    {"id": "u-zhang", "display_name": "张三", "email": "zhang@dushu.test", "kind": "human"},
    {"id": "u-li", "display_name": "李四", "email": "li@dushu.test", "kind": "human"},
    {"id": "ai-1", "display_name": "核对助手", "email": "assistant@dushu.test", "kind": "ai"},
]
DOCUMENTS = [
    {"id": "d-1", "title": "年度方案", "dataset_id": "ds-1"},
    {"id": "d-2", "title": "另一份方案", "dataset_id": "ds-1"},
]
DATASETS = [
    {"id": "ds-1", "display_name": "项目资料", "is_inbox": False, "owner_user_id": "u-owner"},
    {"id": "ds-inbox", "display_name": "我的提交箱", "is_inbox": True, "owner_user_id": "u-owner"},
]


def test_extracts_all_requested_fields_without_creating_a_task():
    text = (
        "请张三审阅《年度方案》\n"
        "约束: 只指出事实与引用问题\n"
        "清单:\n"
        "- 核对数字一致性\n"
        "- 检查引用出处\n"
        "截止 2026-12-25, 结果放到 项目资料\n"
        "允许联网, 不得修改原文"
    )
    result = parse_delegation(
        text, members=MEMBERS, documents=DOCUMENTS, datasets=DATASETS, now=NOW
    )
    assert result["task_created"] is False
    assert result["needs_clarification"] is False
    assert result["ambiguities"] == []
    parsed = result["parsed"]
    assert parsed["assignee_user_id"] == "u-zhang"
    assert parsed["task_type"] == "review"
    assert parsed["article_document_id"] == "d-1"
    assert parsed["deadline_at"] == "2026-12-25T23:59:59"
    assert [item["text"] for item in parsed["checklist"]] == ["核对数字一致性", "检查引用出处"]
    assert any("事实" in item for item in parsed["constraints"])
    assert parsed["result_destination"] == "项目资料"
    assert parsed["result_dataset_id"] == "ds-1"
    assert parsed["network_permission"] is True
    assert parsed["original_edit_permission"] is False


def test_relative_deadline_defaults_and_inbox_destination():
    result = parse_delegation(
        "请李四整理资料, 明天完成, 结果放到提交箱, 不要联网",
        members=MEMBERS,
        documents=DOCUMENTS,
        datasets=DATASETS,
        now=NOW,
        preferred_inbox_owner_id="u-owner",
    )
    parsed = result["parsed"]
    assert parsed["task_type"] == "extract"
    assert parsed["deadline_at"] == "2026-12-20T23:59:59"
    assert parsed["result_dataset_id"] == "ds-inbox"
    assert parsed["network_permission"] is False
    assert parsed["original_edit_permission"] is False
    assert result["needs_clarification"] is False


def test_missing_assignee_creates_no_task_and_asks():
    result = parse_delegation(
        "整理项目资料并总结", members=MEMBERS, documents=DOCUMENTS, datasets=DATASETS, now=NOW
    )
    assert result["task_created"] is False
    assert result["needs_clarification"] is True
    fields = {item["field"]: item for item in result["ambiguities"]}
    assert fields["assignee"]["reason"] == "missing_assignee"
    assert fields["task_type"]["reason"] == "multiple_task_types"
    assert result["parsed"]["assignee_user_id"] is None


def test_same_name_members_are_ambiguous_and_not_silently_chosen():
    members = [
        {"id": "u-1", "display_name": "王五", "email": "w1@dushu.test", "kind": "human"},
        {"id": "u-2", "display_name": "王五", "email": "w2@dushu.test", "kind": "human"},
    ]
    result = parse_delegation(
        "请王五整理资料", members=members, documents=[], datasets=DATASETS, now=NOW
    )
    assert result["needs_clarification"] is True
    assignee = next(item for item in result["ambiguities"] if item["field"] == "assignee")
    assert assignee["reason"] == "same_name_members"
    assert {candidate["id"] for candidate in assignee["candidates"]} == {"u-1", "u-2"}
    assert result["parsed"]["assignee_user_id"] is None


def test_review_without_article_asks_and_multiple_articles_ask():
    missing = parse_delegation(
        "请张三审阅", members=MEMBERS, documents=DOCUMENTS, datasets=DATASETS, now=NOW
    )
    assert missing["needs_clarification"] is True
    assert any(item["field"] == "article" for item in missing["ambiguities"])
    multiple = parse_delegation(
        "请张三审阅《年度方案》和《另一份方案》",
        members=MEMBERS,
        documents=DOCUMENTS,
        datasets=DATASETS,
        now=NOW,
    )
    assert multiple["needs_clarification"] is True
    article = next(item for item in multiple["ambiguities"] if item["field"] == "article")
    assert article["reason"] == "multiple_articles"
    assert {c["id"] for c in article["candidates"]} == {"d-1", "d-2"}


def test_conflicting_permissions_are_ambiguous():
    result = parse_delegation(
        "请李四整理资料, 允许联网但禁止联网, 允许修改原文且不得修改原文",
        members=MEMBERS,
        documents=DOCUMENTS,
        datasets=DATASETS,
        now=NOW,
    )
    fields = {item["field"] for item in result["ambiguities"]}
    assert {"network_permission", "original_edit_permission"} <= fields
    assert result["parsed"]["network_permission"] is False
    assert result["parsed"]["original_edit_permission"] is False
