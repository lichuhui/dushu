"""Source mapping: offsets, pages, immutable versions, stable IDs and fail-closed reads."""

from __future__ import annotations

import pytest

from app.documents import DocumentService
from app.errors import ForbiddenError, SourceIntegrityError
from app.retrieval import RetrievalService, resolve_scope
from tests.conftest import MEMBER_PASSWORD, make_member

PARAGRAPH_A = "甲段落:" + "项目事实与数字基线 " * 45
PARAGRAPH_B = "乙段落:" + "交付边界与验收标准 " * 45
TEXT_V1 = PARAGRAPH_A + "\n\n" + PARAGRAPH_B
TEXT_V2 = TEXT_V1 + "\n\n补充的新版本段落。"


def _service(store, tmp_path) -> DocumentService:
    return DocumentService(store, data_dir=tmp_path / "space-data")


def test_chunk_mapping_resolves_to_exact_original_offsets_across_versions(
    store, owner, project, dataset, tmp_path
):
    service = _service(store, tmp_path)
    uid = owner["user"].id
    first = service.import_document(
        uid,
        dataset.id,
        filename="mapping.md",
        media_type="text/markdown",
        text=TEXT_V1,
    )
    service.process_pending()
    doc_id = first.document["id"]
    detail = service.get_document(uid, doc_id)
    chunks_v1 = detail["versions"][0]["chunks"]
    assert len(chunks_v1) >= 2
    for chunk in chunks_v1:
        mapping = service.resolve_chunk(uid, chunk["id"])
        assert mapping["source_id"] == doc_id
        assert mapping["version"] == 1
        assert mapping["content_hash"] == first.version["content_hash"]
        original = TEXT_V1[mapping["start_offset"] : mapping["end_offset"]]
        assert service.read_chunk_source(uid, chunk["id"]) == original
    all_v1_text = "".join(service.read_chunk_source(uid, chunk["id"]) for chunk in chunks_v1)
    assert "甲段落:" in all_v1_text and "乙段落:" in all_v1_text

    original_v1 = tmp_path / "space-data" / first.version["relative_path"]
    v1_bytes = original_v1.read_bytes()
    second = service.update_document(
        uid,
        doc_id,
        base_hash=first.version["content_hash"],
        filename="mapping.md",
        media_type="text/markdown",
        text=TEXT_V2,
    )
    service.process_pending()
    assert second.document["source_id"] == doc_id
    assert second.version["version"] == 2
    assert original_v1.read_bytes() == v1_bytes

    after = service.get_document(uid, doc_id)
    assert len(after["versions"]) == 2
    v2_chunks = after["versions"][1]["chunks"]
    assert v2_chunks and all(chunk["version"] == 2 for chunk in v2_chunks)
    # Old mappings still resolve to the old immutable version, new mappings to version 2.
    old_mapping = service.resolve_chunk(uid, chunks_v1[0]["id"])
    assert old_mapping["version"] == 1
    assert service.read_chunk_source(uid, chunks_v1[0]["id"]).startswith("甲段落:")
    last_v2 = service.resolve_chunk(uid, v2_chunks[-1]["id"])
    assert last_v2["version"] == 2
    assert "补充的新版本段落" in service.read_chunk_source(uid, v2_chunks[-1]["id"])

    data_v1, meta_v1 = service.read_original(uid, doc_id, 1)
    data_v2, meta_v2 = service.read_original(uid, doc_id, 2)
    assert data_v1 == TEXT_V1.encode() and meta_v1["version"] == 1
    assert data_v2 == TEXT_V2.encode() and meta_v2["version"] == 2


def test_source_mapping_and_originals_require_read_permission(
    store, owner, project, dataset, tmp_path
):
    service = _service(store, tmp_path)
    uid = owner["user"].id
    member = make_member(store, uid, "outsider@dushu.test", "外部成员")
    assert MEMBER_PASSWORD
    submission = service.import_document(
        uid,
        dataset.id,
        filename="private.txt",
        media_type="text/plain",
        text="私有资料内容,成员不可读取。",
    )
    service.process_pending()
    chunk_id = service.get_document(uid, submission.document["id"])["versions"][0]["chunks"][0][
        "id"
    ]
    member_id = member["user"].id
    with pytest.raises(ForbiddenError):
        service.get_document(member_id, submission.document["id"])
    with pytest.raises(ForbiddenError):
        service.resolve_chunk(member_id, chunk_id)
    with pytest.raises(ForbiddenError):
        service.read_chunk_source(member_id, chunk_id)
    with pytest.raises(ForbiddenError):
        service.read_original(member_id, submission.document["id"], 1)
    with pytest.raises(ForbiddenError):
        service.update_document(
            member_id,
            submission.document["id"],
            base_hash=submission.version["content_hash"],
            filename="private.txt",
            media_type="text/plain",
            text="attempted overwrite",
        )


def test_tampered_original_fails_source_reads_closed(store, owner, project, dataset, tmp_path):
    service = _service(store, tmp_path)
    uid = owner["user"].id
    submission = service.import_document(
        uid,
        dataset.id,
        filename="tamper.txt",
        media_type="text/plain",
        text="原文内容保持不可变。",
    )
    service.process_pending()
    chunk_id = service.get_document(uid, submission.document["id"])["versions"][0]["chunks"][0][
        "id"
    ]
    path = tmp_path / "space-data" / submission.version["relative_path"]
    path.write_bytes(b"changed after import")
    with pytest.raises(SourceIntegrityError):
        service.read_chunk_source(uid, chunk_id)
    with pytest.raises(SourceIntegrityError):
        service.read_original(uid, submission.document["id"], 1)


def test_cached_retrieval_rechecks_tampered_original(store, owner, project, dataset, tmp_path):
    service = _service(store, tmp_path)
    uid = owner["user"].id
    submission = service.import_document(
        uid,
        dataset.id,
        filename="cached-tamper.txt",
        media_type="text/plain",
        text="缓存检索必须重新校验原件内容。",
    )
    service.process_pending()
    retrieval = RetrievalService(store, data_dir=tmp_path / "space-data")
    scope = resolve_scope(store, uid, project.id, [dataset.id])
    first = retrieval.search(scope, "缓存检索必须重新校验原件内容", route="lexical")
    assert first["evidence"]
    path = tmp_path / "space-data" / submission.version["relative_path"]
    path.write_bytes(b"tampered after cache warm")
    with pytest.raises(SourceIntegrityError):
        retrieval.search(scope, "缓存检索必须重新校验原件内容", route="lexical")


def test_ready_document_reads_stay_available_while_another_import_is_incomplete(
    store, owner, project, dataset, tmp_path
):
    service = _service(store, tmp_path)
    uid = owner["user"].id
    ready = service.import_document(
        uid,
        dataset.id,
        filename="ready.txt",
        media_type="text/plain",
        text="已就绪资料仍然可以被读取和引用。",
    )
    service.process_pending()
    ready_chunk = service.get_document(uid, ready.document["id"])["versions"][0]["chunks"][0]["id"]

    importing = service.import_document(
        uid,
        dataset.id,
        filename="importing.txt",
        media_type="text/plain",
        text="正在导入的另一份资料,尚未完成索引。",
    )
    with store.session() as db:
        from app.models import ImportJob

        job = db.get(ImportJob, importing.job["id"])
        job.stage = "graph_building"
        job.attempts = 1

    # Reading the already-ready document is never blocked by another document's active job.
    assert service.resolve_chunk(uid, ready_chunk)["document_id"] == ready.document["id"]
    assert "已就绪资料" in service.read_chunk_source(uid, ready_chunk)
    assert (
        service.read_original(uid, ready.document["id"], 1)[0]
        == "已就绪资料仍然可以被读取和引用。".encode()
    )

    # The in-flight document must never appear ready or expose partial chunks before it finishes.
    pending_detail = service.get_document(uid, importing.document["id"])
    assert pending_detail["status"] != "ready"
    assert all(version["chunks"] == [] for version in pending_detail["versions"])
    assert service.get_job(uid, importing.job["id"])["stage"] == "graph_building"
