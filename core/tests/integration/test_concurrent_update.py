"""Competing updates with the same stale base hash are serialized and rejected (Step 05)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress

from app.documents import DocumentService
from app.errors import StaleBaseHashError


def _service(store, tmp_path) -> DocumentService:
    return DocumentService(store, data_dir=tmp_path / "space-data")


def test_only_one_competing_update_wins_and_the_stale_one_is_rejected(
    store, owner, project, dataset, tmp_path
):
    service = _service(store, tmp_path)
    uid = owner["user"].id
    submission = service.import_document(
        uid, dataset.id, filename="base.txt", media_type="text/plain", text="base version"
    )
    service.process_pending()
    base_hash = submission.version["content_hash"]
    doc_id = submission.document["id"]

    def attempt(index: int) -> str:
        try:
            result = service.update_document(
                uid,
                doc_id,
                base_hash=base_hash,
                filename=f"edit-{index}.txt",
                media_type="text/plain",
                text=f"competing edit {index}",
            )
            return f"won:{result.version['version']}"
        except StaleBaseHashError:
            return "stale"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt, [1, 2]))
    assert outcomes.count("stale") == 1, outcomes
    assert sum(1 for outcome in outcomes if outcome.startswith("won:")) == 1

    detail = service.get_document(uid, doc_id)
    assert detail["current_version"] == 2
    assert [version["version"] for version in detail["versions"]] == [1, 2]
    worker = list((tmp_path / "space-data" / "documents" / dataset.id / doc_id).iterdir())
    assert sorted(path.name for path in worker) == ["v1", "v2"]
    assert len(list((worker[0]).iterdir())) == 1
    assert len(list((worker[1]).iterdir())) == 1

    # The winner's new hash becomes the only valid base for the next version.
    current = service.get_document(uid, doc_id)
    next_submission = service.update_document(
        uid,
        doc_id,
        base_hash=current["current_hash"],
        filename="final.txt",
        media_type="text/plain",
        text="final accepted edit",
    )
    assert next_submission.version["version"] == 3

    # Stale submission does not mutate the visible document or create files.
    with suppress(StaleBaseHashError):
        service.update_document(
            uid,
            doc_id,
            base_hash=base_hash,
            filename="very-stale.txt",
            media_type="text/plain",
            text="very stale edit",
        )
    assert service.get_document(uid, doc_id)["current_version"] == 3
    assert len(list((tmp_path / "space-data" / "documents").rglob("*very-stale*"))) == 0
