"""Explicit-save confirmation, conflict-safe fact history and feedback metadata (Step 07)."""

from __future__ import annotations

from app.answers import AnswerService
from app.documents import DocumentService
from app.memory import MemoryService
from app.models import MemoryEntry


def _prepare_source_document(store, owner, dataset):
    documents = DocumentService(store)
    submission = documents.import_document(
        owner["user"].id,
        dataset.id,
        filename="decision.md",
        media_type="text/markdown",
        text="项目预算上限调整为 38 万元。施工范围保持不变。",
    )
    documents.process_pending()
    detail = documents.get_document(owner["user"].id, submission.document["id"])
    chunk_id = detail["versions"][0]["chunks"][0]["id"]
    return documents, submission.document["id"], chunk_id


def test_explicit_save_preview_confirm_links_source_and_writes_destination_note(
    store, owner, project, dataset
):
    service = MemoryService(store)
    uid = owner["user"].id
    documents, source_doc_id, source_chunk_id = _prepare_source_document(store, owner, dataset)
    preview = service.preview_save(
        uid,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="decision",
        text="项目预算为 38 万元",
        fact_key="project.budget",
        source_chunk_id=source_chunk_id,
    )
    assert preview["destination"]["project_id"] == project.id
    assert preview["destination"]["dataset_id"] == dataset.id
    assert preview["destination"]["project_name"] == "示例项目"
    assert preview["destination"]["dataset_name"] == "项目资料"
    assert preview["text"] == "项目预算为 38 万元"
    assert preview["status"] == "pending"

    confirmed = service.confirm_save(uid, preview["preview_id"])
    assert confirmed["duplicate"] is False
    assert confirmed["conflict_detected"] is False
    assert confirmed["classification"] == "new"
    entry = confirmed["entry"]
    assert entry["status"] == "current"
    assert entry["origin"] == "explicit_save"
    assert entry["source_document_id"] == source_doc_id
    assert entry["source_chunk_id"] == source_chunk_id
    assert entry["source_version"] == 1
    note_document_id = confirmed["document_id"]
    assert note_document_id != source_doc_id
    note = documents.get_document(uid, note_document_id)
    assert note["title"].startswith("Memory:")
    assert note["versions"][0]["chunks"]

    duplicate_preview = service.preview_save(
        uid,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="decision",
        text=" 项目预算为   38 万元 ",
        fact_key="project.budget",
    )
    assert duplicate_preview["existing_entries"][0]["id"] == entry["id"]
    duplicate = service.confirm_save(uid, duplicate_preview["preview_id"])
    assert duplicate["duplicate"] is True
    assert duplicate["entry"]["id"] == entry["id"]
    assert len(service.list_entries(uid)) == 1


def test_conflicting_facts_are_preserved_and_supersedes_keeps_history(
    store, owner, project, dataset
):
    service = MemoryService(store)
    uid = owner["user"].id
    first_preview = service.preview_save(
        uid,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="decision",
        text="项目预算为 38 万元",
        fact_key="project.budget",
    )
    first = service.confirm_save(uid, first_preview["preview_id"])["entry"]
    assert first["status"] == "current"

    conflict_preview = service.preview_save(
        uid,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="decision",
        text="项目预算为 42 万元",
        fact_key="project.budget",
    )
    assert conflict_preview["existing_entries"][0]["status"] == "current"
    conflict = service.confirm_save(uid, conflict_preview["preview_id"])
    assert conflict["conflict_detected"] is True
    assert conflict["classification"] == "disputed"
    disputed = conflict["entry"]
    assert disputed["status"] == "disputed"
    assert disputed["conflict_with_ids"] == [first["id"]]

    updated_preview = service.preview_save(
        uid,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="decision",
        text="项目预算为 40 万元",
        fact_key="project.budget",
    )
    updated = service.confirm_save(uid, updated_preview["preview_id"], supersedes_id=first["id"])
    assert updated["classification"] == "supersedes"
    assert updated["superseded_ids"] == [first["id"]]
    new_entry = updated["entry"]
    assert new_entry["status"] == "current"
    assert new_entry["supersedes_id"] == first["id"]

    entries = {item["id"]: item for item in service.list_entries(uid)}
    assert len(entries) == 3
    assert entries[first["id"]]["status"] == "superseded"
    assert entries[first["id"]]["superseded_by_id"] == new_entry["id"]
    assert entries[disputed["id"]]["status"] == "disputed"
    assert entries[new_entry["id"]]["status"] == "current"

    conflicts = service.list_conflicts(uid, project_id=project.id)
    assert len(conflicts) == 1
    group = conflicts[0]
    assert group["fact_key"] == "project.budget"
    assert group["statuses"] == {"current": 1, "superseded": 1, "disputed": 1}
    assert group["has_dispute"] is True
    assert {item["id"] for item in group["entries"]} == set(entries)

    before = {item["id"]: item["text"] for item in entries.values()}
    result = service.reindex_memory(uid, project.id)
    assert result["entries"] == 3
    assert result["preserved"] is True
    after_entries = service.list_entries(uid)
    assert {item["id"]: item["text"] for item in after_entries} == before
    assert {item["id"]: item["status"] for item in after_entries} == {
        first["id"]: "superseded",
        disputed["id"]: "disputed",
        new_entry["id"]: "current",
    }


def test_reindex_reconciles_two_current_conflicts_without_overwriting(
    store, owner, project, dataset
):
    service = MemoryService(store)
    uid = owner["user"].id
    preview_a = service.preview_save(
        uid,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="fact",
        text="外墙颜色为浅灰",
        fact_key="facade.color",
    )
    entry_a = service.confirm_save(uid, preview_a["preview_id"])["entry"]
    preview_b = service.preview_save(
        uid,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="fact",
        text="外墙颜色为米白",
        fact_key="facade.color",
    )
    entry_b = service.confirm_save(uid, preview_b["preview_id"])["entry"]
    # Simulate a legacy/sync anomaly where both rows were marked current.
    with store.session() as db:
        row = db.get(MemoryEntry, entry_b["id"])
        row.status = "current"
        row.conflict_with_ids = []
    result = service.reindex_memory(uid, project.id)
    assert result["preserved"] is True
    assert result["changed"] == 1
    entries = {item["id"]: item for item in service.list_entries(uid)}
    assert entries[entry_a["id"]]["status"] == "current"
    assert entries[entry_b["id"]]["status"] == "disputed"
    assert entries[entry_b["id"]]["conflict_with_ids"] == [entry_a["id"]]
    assert len(entries) == 2


def test_feedback_metadata_is_readable_without_query_or_answer_body(store, owner, project, dataset):
    uid = owner["user"].id
    documents = DocumentService(store)
    documents.import_document(
        uid,
        dataset.id,
        filename="note.txt",
        media_type="text/plain",
        text="项目预算为 38 万元。",
    )
    documents.process_pending()
    answer = AnswerService(store).answer(
        uid, project_id=project.id, dataset_ids=[dataset.id], query="项目预算是多少"
    )
    AnswerService(store).submit_feedback(uid, answer["answer_id"], "useful")

    service = MemoryService(store)
    feedback = service.feedback_states(uid)
    assert len(feedback) == 1
    item = feedback[0]
    assert item["answer_id"] == answer["answer_id"]
    assert item["rating"] == "useful"
    assert item["route"] == answer["route"]
    assert item["dataset_id"] == dataset.id
    assert "query" not in item and "answer" not in item and "text" not in item
    overview = service.overview(uid, project_id=project.id)
    assert overview["counts"]["feedback"] == 1
    assert overview["settings"]["learning_consent"] is False
