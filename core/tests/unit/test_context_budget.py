"""Context assembly: dedupe, adjacent merge, ranking, token budget and evidence backfill."""

from __future__ import annotations

from app.retrieval import assemble_context, dedupe_evidence, estimate_tokens, split_claim_sentences


def block(chunk_id, text, *, score=1.0, doc="doc-1", version=1, index=0, status="current"):
    return {
        "chunk_id": chunk_id,
        "evidence_id": chunk_id,
        "document_id": doc,
        "source_id": doc,
        "version": version,
        "chunk_index": index,
        "start_offset": index * 10,
        "end_offset": index * 10 + len(text),
        "page_start": None,
        "page_end": None,
        "text_hash": "h" * 64,
        "content_hash": "c" * 64,
        "status": status,
        "score": score,
        "text": text,
    }


def test_dedupe_keeps_highest_scoring_copy():
    deduped = dedupe_evidence(
        [
            block("c1", "低分", score=1.0),
            block("c1", "高分", score=3.0),
            block("c2", "其他", score=2.0),
        ]
    )
    by_id = {item["chunk_id"]: item for item in deduped}
    assert len(by_id) == 2
    assert by_id["c1"]["text"] == "高分"


def test_adjacent_chunks_same_version_merge_and_preserve_all_evidence_ids():
    result = assemble_context(
        [
            block("c2", "第二块内容。", score=2.0, index=1),
            block("c1", "第一块内容。", score=3.0, index=0),
        ],
        max_tokens=1000,
    )
    assert len(result["blocks"]) == 1
    merged = result["blocks"][0]
    assert merged["chunk_id"] == "c1" or merged["chunk_index"] == 0
    assert merged["chunk_ids"] == ["c1", "c2"]
    assert merged["evidence_ids"] == ["c1", "c2"]
    assert merged["merged_chunks"] == 2
    assert result["evidence_ids"] == ["c1", "c2"]
    assert "第一块内容" in merged["text"] and "第二块内容" in merged["text"]


def test_chunks_do_not_merge_across_versions_documents_or_superseded_status():
    evidence = [
        block("v1", "旧版本", score=5.0, version=1, index=0, status="superseded"),
        block("v2", "新版本", score=4.0, version=2, index=0, status="current"),
        block("other", "其他文档", score=3.0, doc="doc-2", version=2, index=1, status="current"),
    ]
    result = assemble_context(evidence, max_tokens=1000)
    assert len(result["blocks"]) == 3
    assert result["evidence_ids"] == ["v1", "v2", "other"]


def test_token_budget_drops_lowest_priority_and_is_hard_capped():
    evidence = [
        block(f"c{index}", f"高价值内容 {index} " * 40, score=100 - index, index=index)
        for index in range(6)
    ]
    result = assemble_context(evidence, max_tokens=300)
    assert result["budget_tokens"] == 300
    assert result["used_tokens"] <= 300
    assert sum(estimate_tokens(item["text"]) + 12 for item in result["blocks"]) <= 300
    assert result["blocks"]
    assert result["dropped_evidence_ids"]
    included = set(result["evidence_ids"])
    assert "c0" in included
    assert "c5" not in included


def test_claim_sentence_split_removes_markdown_markers():
    sentences = split_claim_sentences(
        "- 首版只在 Windows 11 x64 上交付。\n2. 检索与回答生成分离;\n# 标题"
    )
    assert any("Windows 11 x64" in item for item in sentences)
    assert any("检索与回答生成分离" in item for item in sentences)
    assert all(item.strip() for item in sentences)
