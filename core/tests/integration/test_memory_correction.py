"""Tracked source-fact memory correction and rebuilt derived memory (Step 11a)."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.documents import DocumentService
from app.errors import ConflictError, ForbiddenError, ValidationError
from app.memory import MemoryService
from app.memory_governance import MemoryCorrectionService
from app.models import AuditEvent, Document, DocumentVersion, MemoryCorrection, MemoryEntry
from tests.conftest import make_member


def _seed_explicit_memory(store, owner, project, dataset, *, text: str) -> dict:
    memory = MemoryService(store)
    preview = memory.preview_save(
        owner["user"].id,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="decision",
        text=text,
        fact_key="project.budget",
    )
    confirmed = memory.confirm_save(owner["user"].id, preview["preview_id"])
    return confirmed


def test_correction_updates_authoritative_note_version_and_preserves_history(
    store, owner, project, dataset
):
    uid = owner["user"].id
    confirmed = _seed_explicit_memory(store, owner, project, dataset, text="项目预算为 38 万元")
    old_entry = confirmed["entry"]
    note_id = confirmed["document_id"]
    documents = DocumentService(store)
    before_doc = documents.get_document(uid, note_id)
    assert before_doc["title"].startswith("Memory:")
    assert len(before_doc["versions"]) == 1
    old_version = before_doc["versions"][0]
    old_chunks = old_version["chunks"]
    assert old_chunks
    with store.session() as db:
        old_row = db.get(DocumentVersion, old_version["id"])
        assert old_row is not None
        old_path = documents._version_path(old_row)
        old_bytes = old_path.read_bytes()

    service = MemoryCorrectionService(store)
    result = service.correct_entry(
        uid,
        old_entry["id"],
        new_text="项目预算为 40 万元",
        reason="owner corrected source fact",
    )
    new_entry = result["entry"]
    assert result["rebuilt"] is True
    assert result["document_id"] == note_id
    assert result["version"] == 2
    assert new_entry["id"] != old_entry["id"]
    assert new_entry["text"] == "项目预算为 40 万元"
    assert new_entry["status"] == "current"
    assert new_entry["origin"] == "correction"
    assert new_entry["supersedes_id"] == old_entry["id"]
    assert new_entry["source_document_id"] == note_id
    assert new_entry["source_version"] == 2
    assert new_entry["source_chunk_id"] == result["chunk_id"]
    assert new_entry["confirmed_by"] == uid
    assert result["previous_entry"]["status"] == "superseded"
    assert result["previous_entry"]["superseded_by_id"] == new_entry["id"]
    assert result["previous_entry"]["text"] == "项目预算为 38 万元"

    correction = result["correction"]
    assert correction["previous_entry_id"] == old_entry["id"]
    assert correction["corrected_entry_id"] == new_entry["id"]
    assert correction["corrected_by_user_id"] == uid
    assert correction["reason"] == "owner corrected source fact"
    assert correction["source_document_id"] == note_id
    assert correction["source_version"] == 2

    after_doc = documents.get_document(uid, note_id)
    assert after_doc["current_version"] == 2
    assert after_doc["status"] == "ready"
    assert len(after_doc["versions"]) == 2
    newest = after_doc["versions"][-1]
    assert newest["version"] == 2
    assert newest["chunks"]
    assert newest["chunks"][0]["id"] == result["chunk_id"]
    assert after_doc["versions"][0]["content_hash"] == old_version["content_hash"]
    assert old_path.read_bytes() == old_bytes

    with store.session() as db:
        old_db = db.get(MemoryEntry, old_entry["id"])
        assert old_db is not None
        assert old_db.status == "superseded"
        assert old_db.text == "项目预算为 38 万元"
        assert old_db.superseded_by_id == new_entry["id"]
        count = len(list(db.scalars(select(MemoryEntry))))
        assert count == 2
        assert db.get(MemoryCorrection, correction["id"]) is not None
        note_row = db.get(Document, note_id)
        assert note_row is not None and note_row.current_version == 2
        audits = list(
            db.scalars(select(AuditEvent).where(AuditEvent.action == "memory_entry.corrected"))
        )
        assert len(audits) == 1
        detail_text = json.dumps(audits[0].detail or {}, ensure_ascii=False)
        assert "40 万元" not in detail_text
        assert "owner corrected source fact" not in detail_text
        assert "new_text" not in detail_text

    visible = MemoryService(store).list_entries(uid)
    assert [item["status"] for item in visible] == ["current", "superseded"]
    corrections = service.list_corrections(uid, project_id=project.id)
    assert len(corrections) == 1 and corrections[0]["id"] == correction["id"]

    with pytest.raises(ValidationError):
        service.correct_entry(uid, new_entry["id"], new_text="  项目预算为 40 万元  ")
    with pytest.raises(ConflictError):
        service.correct_entry(uid, old_entry["id"], new_text="再次修改旧条目")


def test_correction_for_source_linked_entry_creates_new_correction_note_without_editing_source(
    store, owner, project, dataset
):
    uid = owner["user"].id
    documents = DocumentService(store)
    source = documents.import_document(
        uid,
        dataset.id,
        filename="decision.md",
        media_type="text/markdown",
        text="项目预算上限调整为 38 万元。施工范围保持不变。",
    )
    documents.process_pending()
    source_id = source.document["id"]
    source_detail = documents.get_document(uid, source_id)
    source_chunk_id = source_detail["versions"][0]["chunks"][0]["id"]
    source_hash = source_detail["current_hash"]
    memory = MemoryService(store)
    preview = memory.preview_save(
        uid,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="decision",
        text="项目预算为 38 万元",
        fact_key="project.budget",
        source_chunk_id=source_chunk_id,
    )
    confirmed = memory.confirm_save(uid, preview["preview_id"])
    assert confirmed["entry"]["source_document_id"] == source_id

    result = MemoryCorrectionService(store).correct_entry(
        uid, confirmed["entry"]["id"], new_text="项目预算为 40 万元"
    )
    assert result["document_id"] != source_id
    assert result["rebuilt"] is True
    assert result["entry"]["origin"] == "correction"
    note = documents.get_document(uid, result["document_id"])
    assert note["title"].startswith("Memory correction:")
    assert note["status"] == "ready"
    assert note["versions"][0]["chunks"]
    source_after = documents.get_document(uid, source_id)
    assert source_after["current_version"] == 1
    assert source_after["current_hash"] == source_hash


def test_correction_authorization_rejects_unrelated_member(store, owner, project, dataset):
    member = make_member(store, owner["user"].id, "other@dushu.test", "其他成员")["user"]
    confirmed = _seed_explicit_memory(store, owner, project, dataset, text="项目预算为 38 万元")
    with pytest.raises(ForbiddenError):
        MemoryCorrectionService(store).correct_entry(
            member.id, confirmed["entry"]["id"], new_text="成员无权改写的文本"
        )
