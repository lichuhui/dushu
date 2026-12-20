"""A44 isolated-restore regression evaluator over a frozen 50-question subset.

Seeds the frozen corpus into a disposable live store, measures metrics, creates an encrypted
backup, deletes one unreferenced distractor document (writing a deletion receipt), restores the
backup into an isolated target, and measures the same 50 questions on the restored store after
the deletion ledger is replayed. Every core metric must drop by at most 2 percentage points.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

CORE_ROOT = Path(__file__).resolve().parents[1]
if str(CORE_ROOT) not in sys.path:
    sys.path.insert(0, str(CORE_ROOT))

from sqlalchemy import select  # noqa: E402

from app.answers import REFUSAL_TEXT, AnswerService  # noqa: E402
from app.backup import BackupService  # noqa: E402
from app.deletion import DeletionService  # noqa: E402
from app.documents import DocumentService  # noqa: E402
from app.models import Document, DocumentChunk  # noqa: E402
from app.restore import RestoreService  # noqa: E402
from app.storage import MetadataStore  # noqa: E402
from scripts.evaluate import _seed_corpus, _verify_claim  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REGRESSION = ROOT / "tests" / "eval" / "restore_regression_50.json"
CORE_METRICS = (
    "recall_at_10",
    "multihop_recall_at_10",
    "citation_support_rate",
    "correct_refusal_rate",
)
RATE_METRICS = (*CORE_METRICS, "unsupported_factual_claim_rate")


def _measure(
    payload: dict[str, Any],
    store: MetadataStore,
    data_dir: Path,
    *,
    owner_id: str,
    project_id: str,
    dataset_id: str,
    key_to_document: dict[str, str],
) -> dict[str, Any]:
    documents = DocumentService(store, data_dir=data_dir)
    answers = AnswerService(store, data_dir=data_dir)
    with store.session() as db:
        rows = db.execute(
            select(DocumentChunk.id, DocumentChunk.document_id).where(
                DocumentChunk.document_id.in_(list(key_to_document.values()))
            )
        )
        chunk_to_document = {row[0]: row[1] for row in rows}
    chunk_cache: dict[str, dict[str, Any]] = {}
    source_cache: dict[str, str] = {}
    answerable_total = answerable_hits = 0
    multihop_total = multihop_hits = 0
    unanswerable_total = unanswerable_correct = 0
    total_claims = unsupported_claims = 0
    for question in payload["questions"]:
        category = question["category"]
        answer = answers.answer(
            owner_id,
            project_id=project_id,
            dataset_ids=[dataset_id],
            query=question["query"],
        )
        for claim in answer["claims"]:
            total_claims += 1
            if not _verify_claim(
                claim,
                documents=documents,
                owner_id=owner_id,
                chunk_cache=chunk_cache,
                source_cache=source_cache,
            ):
                unsupported_claims += 1
        if category == "unanswerable":
            unanswerable_total += 1
            if (
                answer["refused"] is True
                and answer["text"] == REFUSAL_TEXT
                and not answer["claims"]
                and not answer["citations"]
            ):
                unanswerable_correct += 1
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
        if category == "multihop":
            multihop_total += 1
            if hit:
                multihop_hits += 1
    recall_at_10 = answerable_hits / answerable_total if answerable_total else 0.0
    multihop = multihop_hits / multihop_total if multihop_total else 0.0
    support = (total_claims - unsupported_claims) / total_claims if total_claims else 0.0
    unsupported = unsupported_claims / total_claims if total_claims else 1.0
    refusal = unanswerable_correct / unanswerable_total if unanswerable_total else 0.0
    return {
        "recall_at_10": round(recall_at_10, 4),
        "multihop_recall_at_10": round(multihop, 4),
        "citation_support_rate": round(support, 4),
        "unsupported_factual_claim_rate": round(unsupported, 4),
        "correct_refusal_rate": round(refusal, 4),
        "counts": {
            "answerable_total": answerable_total,
            "answerable_hits": answerable_hits,
            "multihop_total": multihop_total,
            "multihop_hits": multihop_hits,
            "total_claims": total_claims,
            "unsupported_claims": unsupported_claims,
            "unanswerable_total": unanswerable_total,
            "unanswerable_correct": unanswerable_correct,
        },
    }


def evaluate_restore(payload: dict[str, Any]) -> dict[str, Any]:
    started = time.monotonic()
    max_drop = float(payload.get("max_metric_drop", 0.02))
    with tempfile.TemporaryDirectory(prefix="dushu-restore-eval-") as tmp:
        root = Path(tmp)
        live_dir = root / "live"
        store = MetadataStore(data_dir=live_dir)
        restored_store: MetadataStore | None = None
        try:
            seeded = _seed_corpus(store, root, payload)
            owner_id = seeded["owner_id"]
            project_id = seeded["project_id"]
            dataset_id = seeded["dataset_id"]
            key_to_document = seeded["key_to_document"]
            before = _measure(
                payload,
                store,
                live_dir,
                owner_id=owner_id,
                project_id=project_id,
                dataset_id=dataset_id,
                key_to_document=key_to_document,
            )

            # Pick a distractor not referenced by any question in this regression subset.
            gold_keys = {
                key for question in payload["questions"] for key in question["gold_documents"]
            }
            delete_key = next(
                doc["key"] for doc in reversed(payload["documents"]) if doc["key"] not in gold_keys
            )
            deleted_doc_id = key_to_document[delete_key]
            # Logical-only delete keeps the document in the pre-delete backup and writes the
            # deletion receipt, so ledger replay prevents resurrection on restore.
            backup_dir = root / "backups"
            deletion = DeletionService(store).request_delete(
                owner_id, deleted_doc_id, process=False
            )
            backup = BackupService(store, backup_dir=backup_dir).create_backup(
                owner_id, kind="manual"
            )
            restored_target = root / "restored"
            restore = RestoreService(store, backup_dir=backup_dir).restore_backup(
                owner_id, backup["backup_id"], restored_target
            )
            if not restore["members_access_ready"] or not restore["reconciliation"]["consistent"]:
                raise RuntimeError("restore did not reconcile before member access")
            restored_store = MetadataStore(
                db_path=restored_target / "metadata.db",
                key_path=store.key_path,
            )
            with restored_store.session() as db:
                revived = db.get(Document, deleted_doc_id) is not None
            if revived:
                raise RuntimeError("deleted document revived after restore and ledger replay")
            after = _measure(
                payload,
                restored_store,
                restored_target,
                owner_id=owner_id,
                project_id=project_id,
                dataset_id=dataset_id,
                key_to_document=key_to_document,
            )
            deltas = {}
            for metric in CORE_METRICS:
                deltas[metric] = round(before[metric] - after[metric], 4)
            deltas["unsupported_factual_claim_rate"] = round(
                after["unsupported_factual_claim_rate"] - before["unsupported_factual_claim_rate"],
                4,
            )
            metric_gate = all(delta <= max_drop for delta in deltas.values())
            return {
                "suite": "restore-regression",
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
                    "evaluator": "evaluate_restore.py-v1",
                },
                "run_at": datetime.now(UTC).isoformat(),
                "duration_seconds": round(time.monotonic() - started, 3),
                "questions": len(payload["questions"]),
                "max_metric_drop": max_drop,
                "metrics_before": before,
                "metrics_after": after,
                "deltas": deltas,
                "deleted_document_key": delete_key,
                "deleted_document_revived": revived,
                "deletion_receipt_id": deletion["id"],
                "restore": {
                    "backup_id": restore["backup_id"],
                    "status": restore["status"],
                    "reconciliation": restore["reconciliation"],
                    "replay": restore["replay"],
                    "rpo_seconds": restore["rpo_seconds"],
                    "rto_seconds": restore["rto_seconds"],
                    "rpo_within_24h": restore["rpo_within_24h"],
                    "rto_within_2h": restore["rto_within_2h"],
                    "members_access_ready": restore["members_access_ready"],
                },
                "gates": {
                    "metric_drop_within_2pp": metric_gate,
                    "deleted_content_not_revived": revived is False,
                    "rpo_within_24h": restore["rpo_within_24h"],
                    "rto_within_2h": restore["rto_within_2h"],
                    "reconciliation_consistent": restore["reconciliation"]["consistent"],
                },
                "passed": bool(
                    metric_gate
                    and revived is False
                    and restore["rpo_within_24h"]
                    and restore["rto_within_2h"]
                    and restore["reconciliation"]["consistent"]
                ),
            }
        finally:
            if restored_store is not None:
                restored_store.close()
            store.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate isolated restore regression (A44).")
    parser.add_argument("--questions", type=Path, default=DEFAULT_REGRESSION)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    payload = json.loads(args.questions.read_text(encoding="utf-8"))
    report = evaluate_restore(payload)
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output is not None:
        output_path = args.output if args.output.is_absolute() else ROOT / args.output
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")
    print(rendered)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
