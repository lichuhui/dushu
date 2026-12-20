"""Document identity, immutable versions, duplicates and stale hash rejection (Step 05)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from app.documents import DocumentService
from app.errors import SecretDetectedError, StaleBaseHashError, ValidationError

TEXT_V1 = "# 项目决定\n\n预算上限为 42 万元。\n\n交付里程碑为三个阶段。\n"
TEXT_V2 = "# 项目决定\n\n预算上限调整为 45 万元。\n\n交付里程碑为四个阶段。\n"


def _service(store, tmp_path) -> DocumentService:
    return DocumentService(store, data_dir=tmp_path / "space-data")


def test_import_creates_stable_source_identity_and_duplicate_imports_create_no_duplicates(
    store, owner, project, dataset, tmp_path
):
    service = _service(store, tmp_path)
    uid = owner["user"].id
    submission = service.import_document(
        uid,
        dataset.id,
        filename="plan.md",
        media_type="text/markdown",
        data=TEXT_V1.encode(),
        data_class="L1",
    )
    assert submission.duplicate is False
    assert submission.document["id"] == submission.version["document_id"]
    assert submission.document["source_id"] == submission.document["id"]
    assert submission.version["content_hash"] == hashlib.sha256(TEXT_V1.encode()).hexdigest()
    assert submission.document["status"] == "queued"
    assert submission.job["stage"] == "queued"

    # Identical content under a different filename is still the same visible document.
    again = service.import_document(
        uid,
        dataset.id,
        filename="copy-of-plan.md",
        media_type="text/markdown",
        data=TEXT_V1.encode(),
    )
    assert again.duplicate is True
    assert again.document["id"] == submission.document["id"]
    assert again.version["id"] == submission.version["id"]
    assert len(service.list_documents(uid, dataset.id)) == 1
    assert len(service.list_jobs(uid, dataset.id)) == 1

    # A different dataset gets its own independent document identity.
    other_dataset = service.permissions.create_dataset(
        uid, project_id=project.id, display_name="另一个数据集"
    )
    other = service.import_document(
        uid,
        other_dataset.id,
        filename="plan.md",
        media_type="text/markdown",
        data=TEXT_V1.encode(),
    )
    assert other.document["id"] != submission.document["id"]


def test_update_creates_new_immutable_version_rejects_stale_base_and_preserves_originals(
    store, owner, project, dataset, tmp_path
):
    service = _service(store, tmp_path)
    uid = owner["user"].id
    first = service.import_document(
        uid,
        dataset.id,
        filename="plan.md",
        media_type="text/markdown",
        data=TEXT_V1.encode(),
    )
    doc_id = first.document["id"]
    service.process_pending()
    ready = service.get_document(uid, doc_id)
    assert ready["status"] == "ready"
    v1_path = tmp_path / "space-data" / first.version["relative_path"]
    original_v1 = v1_path.read_bytes()
    assert original_v1 == TEXT_V1.encode()

    second = service.update_document(
        uid,
        doc_id,
        base_hash=first.version["content_hash"],
        filename="plan.md",
        media_type="text/markdown",
        data=TEXT_V2.encode(),
        title="项目决定 v2",
    )
    assert second.duplicate is False
    assert second.document["id"] == doc_id
    assert second.version["version"] == 2
    assert second.version["content_hash"] == hashlib.sha256(TEXT_V2.encode()).hexdigest()
    assert v1_path.read_bytes() == original_v1
    v2_path = tmp_path / "space-data" / second.version["relative_path"]
    assert v2_path.read_bytes() == TEXT_V2.encode()
    assert v2_path != v1_path

    # Stale base hash submission is rejected before any write.
    with pytest.raises(StaleBaseHashError):
        service.update_document(
            uid,
            doc_id,
            base_hash=first.version["content_hash"],
            filename="plan.md",
            media_type="text/markdown",
            data=b"stale overwrite attempt",
            data_class="L1",
        )
    assert not list((tmp_path / "space-data").rglob("*stale*"))

    detail = service.get_document(uid, doc_id)
    assert [version["version"] for version in detail["versions"]] == [1, 2]
    assert detail["current_version"] == 2
    assert detail["title"] == "项目决定 v2"
    # Version 1 source mapping remains intact after version 2.
    assert detail["versions"][0]["chunks"]
    assert all(chunk["version"] == 1 for chunk in detail["versions"][0]["chunks"])


def test_metadata_tables_never_store_document_bodies(store, owner, project, dataset, tmp_path):
    service = _service(store, tmp_path)
    phrase = "仅存在于原件与内存中的正文片段 7f3a9c"
    submission = service.import_document(
        owner["user"].id,
        dataset.id,
        filename="secret-body.txt",
        media_type="text/plain",
        text=phrase,
    )
    service.process_pending()
    db_bytes = store.db_path.read_bytes()
    assert phrase.encode() not in db_bytes
    stored = tmp_path / "space-data" / submission.version["relative_path"]
    assert phrase in stored.read_text(encoding="utf-8")


def test_secret_material_is_rejected_before_any_file_or_metadata_is_written(
    store, owner, project, dataset, tmp_path
):
    service = _service(store, tmp_path)
    uid = owner["user"].id
    samples = [
        "password = SuperSecret123!",
        "-----BEGIN RSA PRIVATE KEY-----\nabc",
        "AKIAABCDEFGHIJKLMNOP",
        "ghp_abcdefghijklmnopqrstuvwxyz0123",
        "sk-abcdefghijklmnopqrstuvwx",
        "恢复码: ABCD-EFGH-IJKL-MNOP",
    ]
    for index, text in enumerate(samples):
        with pytest.raises(SecretDetectedError):
            service.import_document(
                uid,
                dataset.id,
                filename=f"leak-{index}.txt",
                media_type="text/plain",
                text=text,
            )
    assert service.list_documents(uid, dataset.id) == []
    assert not (tmp_path / "space-data" / "documents").exists()

    with pytest.raises(ValidationError):
        service.import_document(
            uid,
            dataset.id,
            filename="valid.txt",
            media_type="text/plain",
            text="普通资料内容",
            data_class="L9",
        )
    assert service.list_documents(uid, dataset.id) == []


def test_only_dataset_writers_may_import_or_update(store, owner, project, dataset, tmp_path):
    from tests.conftest import MEMBER_PASSWORD, make_member

    service = _service(store, tmp_path)
    member = make_member(store, owner["user"].id, "reader@dushu.test", "只读成员")
    from app.errors import ForbiddenError

    with pytest.raises(ForbiddenError):
        service.import_document(
            member["user"].id,
            dataset.id,
            filename="nope.txt",
            media_type="text/plain",
            text="member cannot write",
        )
    submission = service.import_document(
        owner["user"].id,
        dataset.id,
        filename="ok.txt",
        media_type="text/plain",
        text="owner content",
    )
    with pytest.raises(ForbiddenError):
        service.update_document(
            member["user"].id,
            submission.document["id"],
            base_hash=submission.version["content_hash"],
            filename="ok.txt",
            media_type="text/plain",
            text="member overwrite",
        )
    assert MEMBER_PASSWORD and Path(tmp_path).exists()
