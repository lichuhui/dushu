"""Frozen 300-question evaluation set integrity checks (Step 06)."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATASET_PATH = ROOT / "tests" / "eval" / "questions_v1.json"
EXPECTED_CATEGORIES = {
    "exact": 80,
    "semantic": 60,
    "multihop": 60,
    "temporal": 30,
    "summary": 30,
    "unanswerable": 40,
}
SECRET_LIKE = re.compile(r"(sk-[A-Za-z0-9]{16,}|BEGIN [A-Z ]*PRIVATE KEY|password\s*[:=])")


def _load():
    return json.loads(DATASET_PATH.read_text(encoding="utf-8"))


def test_frozen_dataset_has_exact_category_counts_and_targets():
    payload = _load()
    assert payload["dataset_id"] == "dushu-eval-knowledge-v1"
    assert payload["frozen"] is True
    assert payload["categories"] == EXPECTED_CATEGORIES
    assert len(payload["questions"]) == 300
    counted = Counter(question["category"] for question in payload["questions"])
    assert dict(counted) == EXPECTED_CATEGORIES
    assert payload["metrics_targets"] == {
        "recall_at_10": 0.85,
        "multihop_recall_at_10": 0.80,
        "citation_support_rate": 0.95,
        "unsupported_factual_claim_rate_max": 0.03,
        "correct_refusal_rate": 0.95,
    }


def test_questions_and_documents_are_unique_referentially_valid_and_sanitized():
    payload = _load()
    document_keys = [doc["key"] for doc in payload["documents"]]
    assert len(payload["documents"]) >= 100
    assert len(payload.get("sessions", [])) >= 50
    session_ids = [session["id"] for session in payload["sessions"]]
    assert len(set(session_ids)) == len(session_ids)
    assert all(session["turns"] for session in payload["sessions"])
    assert len(set(document_keys)) == len(document_keys)
    assert len({doc["filename"] for doc in payload["documents"]}) == len(document_keys)
    assert len({doc["title"] for doc in payload["documents"]}) == len(document_keys)
    for doc in payload["documents"]:
        assert doc["text"].strip()
        assert doc["media_type"] == "text/markdown"
        assert doc["data_class"] == "L1"

    question_ids = [question["id"] for question in payload["questions"]]
    queries = [question["query"] for question in payload["questions"]]
    assert len(set(question_ids)) == 300
    assert len(set(queries)) == 300
    for question in payload["questions"]:
        assert question["query"].strip()
        assert set(question["gold_documents"]) <= set(document_keys)
        if question["category"] == "unanswerable":
            assert question["gold_documents"] == []
        else:
            assert question["gold_documents"], question["id"]
        if question["category"] in {"multihop", "summary"}:
            assert len(question["gold_documents"]) in {1, 2}
    assert SECRET_LIKE.search(DATASET_PATH.read_text(encoding="utf-8")) is None
