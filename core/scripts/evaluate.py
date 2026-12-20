"""Offline, real-retrieval evaluator for the frozen 300-question knowledge suite (Step 06).

The evaluator seeds a disposable metadata store with the frozen corpus, then runs the real
DocumentService + AnswerService stack. It computes:
- Recall@10 over answerable gold documents (multi-hop/summary pairs require both documents)
- multi-hop Recall@10
- citation support rate (claim text appears in the cited chunk's verified original slice)
- unsupported factual claim rate
- correct refusal rate on unanswerable questions

No metric is hard-coded: a failing run exits non-zero and writes the measured values.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

CORE_ROOT = Path(__file__).resolve().parents[1]
if str(CORE_ROOT) not in sys.path:
    sys.path.insert(0, str(CORE_ROOT))

from sqlalchemy import select  # noqa: E402

from app import auth  # noqa: E402  # noqa: E402
from app.answers import REFUSAL_TEXT, AnswerService  # noqa: E402
from app.documents import DocumentService  # noqa: E402
from app.models import DocumentChunk  # noqa: E402
from app.permissions import PermissionService  # noqa: E402
from app.storage import MetadataStore  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_QUESTIONS = ROOT / "tests" / "eval" / "questions_v1.json"


def _seed_corpus(store: MetadataStore, tmp_path: Path, payload: dict[str, Any]) -> dict[str, Any]:
    owner = auth.bootstrap_owner(
        store,
        email="eval-owner@dushu.test",
        password="Eval-passphrase-2026!",  # noqa: S106
        display_name="评估所有者",
    )
    permissions = PermissionService(store)
    project = permissions.create_project(owner.id, "冻结评测项目")
    dataset = permissions.create_dataset(
        owner.id, project_id=project.id, display_name="冻结评测语料"
    )
    documents = DocumentService(store, data_dir=Path(store.data_dir))
    key_to_document: dict[str, str] = {}
    for spec in payload["documents"]:
        submission = documents.import_document(
            owner.id,
            dataset.id,
            filename=spec["filename"],
            media_type=spec["media_type"],
            text=spec["text"],
            title=spec["title"],
            data_class=spec.get("data_class", "L1"),
        )
        key_to_document[spec["key"]] = submission.document["id"]
    documents.process_pending(limit=1000)
    with store.session() as db:
        rows = list(
            db.execute(
                select(DocumentChunk.id, DocumentChunk.document_id).where(
                    DocumentChunk.document_id.in_(list(key_to_document.values()))
                )
            )
        )
    chunk_to_document = {row[0]: row[1] for row in rows}
    if len(chunk_to_document) == 0:
        raise RuntimeError("evaluation corpus produced no chunks")
    return {
        "owner_id": owner.id,
        "project_id": project.id,
        "dataset_id": dataset.id,
        "documents": documents,
        "key_to_document": key_to_document,
        "chunk_to_document": chunk_to_document,
    }


def _verify_claim(
    claim: dict[str, Any],
    *,
    documents: DocumentService,
    owner_id: str,
    chunk_cache: dict[str, dict[str, Any]],
    source_cache: dict[str, str],
) -> bool:
    citations = claim.get("citations") or []
    if not citations:
        return False
    for citation in citations:
        chunk_id = citation.get("chunk_id")
        if not chunk_id:
            return False
        if chunk_id not in chunk_cache:
            chunk_cache[chunk_id] = documents.resolve_chunk(owner_id, chunk_id)
        mapping = chunk_cache[chunk_id]
        if citation.get("start_offset") != mapping["start_offset"]:
            return False
        if citation.get("end_offset") != mapping["end_offset"]:
            return False
        if citation.get("document_id") != mapping["document_id"]:
            return False
        if citation.get("source_id") != mapping["source_id"]:
            return False
        if citation.get("content_hash") != mapping["content_hash"]:
            return False
        if citation.get("text_hash") != mapping["text_hash"]:
            return False
        if chunk_id not in source_cache:
            source_cache[chunk_id] = documents.read_chunk_source(owner_id, chunk_id)
        source = source_cache[chunk_id]
        quote = citation.get("quote")
        if not quote or quote != source:
            return False
        if claim.get("quote") not in source:
            return False
        if claim.get("text") not in source:
            return False
    return True


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="dushu-eval-") as tmp:
        tmp_path = Path(tmp)
        store = MetadataStore(data_dir=tmp_path / "store")
        try:
            seeded = _seed_corpus(store, tmp_path, payload)
            owner_id = seeded["owner_id"]
            documents = seeded["documents"]
            answer_service = AnswerService(store, data_dir=Path(store.data_dir))
            chunk_to_document = seeded["chunk_to_document"]
            key_to_document = seeded["key_to_document"]
            chunk_cache: dict[str, dict[str, Any]] = {}
            source_cache: dict[str, str] = {}

            per_category: dict[str, Counter[str]] = {}
            route_counts: Counter[str] = Counter()
            degraded_count = 0
            total_claims = 0
            unsupported_claims = 0
            unsupported_examples: list[dict[str, str]] = []
            recall_misses: list[dict[str, str]] = []
            refusal_misses: list[dict[str, str]] = []
            answerable_total = 0
            answerable_hits = 0
            multihop_total = 0
            multihop_hits = 0
            unanswerable_total = 0
            unanswerable_correct = 0

            for question in payload["questions"]:
                category = question["category"]
                stats = per_category.setdefault(
                    category, Counter({"total": 0, "recall_hits": 0, "refused": 0, "claims": 0})
                )
                stats["total"] += 1
                answer = answer_service.answer(
                    owner_id,
                    project_id=seeded["project_id"],
                    dataset_ids=[seeded["dataset_id"]],
                    query=question["query"],
                )
                route_counts[answer["route"]] += 1
                if answer["degraded"]:
                    degraded_count += 1
                if answer["refused"]:
                    stats["refused"] += 1

                for claim in answer["claims"]:
                    total_claims += 1
                    stats["claims"] += 1
                    supported = _verify_claim(
                        claim,
                        documents=documents,
                        owner_id=owner_id,
                        chunk_cache=chunk_cache,
                        source_cache=source_cache,
                    )
                    if not supported:
                        unsupported_claims += 1
                        if len(unsupported_examples) < 20:
                            unsupported_examples.append(
                                {
                                    "question_id": question["id"],
                                    "claim_id": str(claim.get("claim_id", "")),
                                }
                            )

                if category == "unanswerable":
                    unanswerable_total += 1
                    correct = (
                        answer["refused"] is True
                        and answer["text"] == REFUSAL_TEXT
                        and not answer["claims"]
                        and not answer["citations"]
                    )
                    if correct:
                        unanswerable_correct += 1
                        stats["recall_hits"] += 1
                    elif len(refusal_misses) < 20:
                        refusal_misses.append(
                            {"question_id": question["id"], "reason": "not_refused"}
                        )
                    continue

                top_documents = {
                    chunk_to_document[chunk_id]
                    for chunk_id in answer["evidence_ids"]
                    if chunk_id in chunk_to_document
                }
                gold_ids = [key_to_document[key] for key in question["gold_documents"]]
                hit = bool(gold_ids) and all(gold_id in top_documents for gold_id in gold_ids)
                answerable_total += 1
                if hit:
                    answerable_hits += 1
                    stats["recall_hits"] += 1
                elif len(recall_misses) < 20:
                    recall_misses.append(
                        {"question_id": question["id"], "reason": "gold_document_not_in_top10"}
                    )
                if category == "multihop":
                    multihop_total += 1
                    if hit:
                        multihop_hits += 1

            recall_at_10 = answerable_hits / answerable_total if answerable_total else 0.0
            multihop_recall = multihop_hits / multihop_total if multihop_total else 0.0
            citation_support = (
                (total_claims - unsupported_claims) / total_claims if total_claims else 0.0
            )
            unsupported_rate = unsupported_claims / total_claims if total_claims else 1.0
            refusal_rate = unanswerable_correct / unanswerable_total if unanswerable_total else 0.0
            targets = payload["metrics_targets"]
            gates = {
                "recall_at_10": recall_at_10 >= targets["recall_at_10"],
                "multihop_recall_at_10": multihop_recall >= targets["multihop_recall_at_10"],
                "citation_support_rate": citation_support >= targets["citation_support_rate"],
                "unsupported_factual_claim_rate": unsupported_rate
                <= targets["unsupported_factual_claim_rate_max"],
                "correct_refusal_rate": refusal_rate >= targets["correct_refusal_rate"],
            }
            categories = {
                name: {
                    "total": int(stats["total"]),
                    "recall_hits": int(stats["recall_hits"]),
                    "refused": int(stats["refused"]),
                    "claims": int(stats["claims"]),
                }
                for name, stats in sorted(per_category.items())
            }
            return {
                "suite": "knowledge",
                "dataset_id": payload["dataset_id"],
                "dataset_version": payload["version"],
                "data_version": {
                    "dataset_id": payload["dataset_id"],
                    "version": payload["version"],
                    "documents": len(payload["documents"]),
                    "sessions": len(payload.get("sessions", [])),
                    "questions": len(payload["questions"]),
                },
                "model_version": {
                    "embedding": "dushu-local-hash-embedding-v1",
                    "answer": "dushu-extractive-citation-v1",
                    "evaluator": "evaluate.py-v2",
                },
                "run_at": datetime.now(UTC).isoformat(),
                "duration_seconds": round(time.monotonic() - started, 3),
                "corpus_documents": len(payload["documents"]),
                "corpus_sessions": len(payload.get("sessions", [])),
                "corpus_chunks": len(chunk_to_document),
                "questions": len(payload["questions"]),
                "metrics": {
                    "recall_at_10": round(recall_at_10, 4),
                    "answerable_total": answerable_total,
                    "answerable_hits": answerable_hits,
                    "multihop_recall_at_10": round(multihop_recall, 4),
                    "multihop_total": multihop_total,
                    "multihop_hits": multihop_hits,
                    "total_claims": total_claims,
                    "unsupported_claims": unsupported_claims,
                    "citation_support_rate": round(citation_support, 4),
                    "unsupported_factual_claim_rate": round(unsupported_rate, 4),
                    "correct_refusal_rate": round(refusal_rate, 4),
                    "unanswerable_total": unanswerable_total,
                    "unanswerable_correct": unanswerable_correct,
                },
                "targets": targets,
                "gates": gates,
                "passed": all(gates.values()),
                "degraded_answers": degraded_count,
                "route_counts": dict(sorted(route_counts.items())),
                "categories": categories,
                "recall_misses": recall_misses,
                "refusal_misses": refusal_misses,
                "unsupported_examples": unsupported_examples,
            }
        finally:
            store.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate Dushu Step 06 knowledge retrieval quality."
    )
    parser.add_argument("--suite", choices=["knowledge"], default="knowledge")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    payload = json.loads(args.questions.read_text(encoding="utf-8"))
    report = evaluate(payload)
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output is not None:
        output_path = args.output if args.output.is_absolute() else ROOT / args.output
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")
    print(rendered)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
