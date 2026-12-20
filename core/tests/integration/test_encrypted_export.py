"""Owner-only encrypted project export with authenticated integrity (Step 11a)."""

from __future__ import annotations

import base64
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.documents import DocumentService
from app.errors import DecryptionError, ForbiddenError, NotFoundError, ValidationError
from app.main import create_app
from app.memory import MemoryService
from app.memory_governance import (
    EXPORT_ARCHIVE_FORMAT,
    EXPORT_FORMAT,
    EncryptedExportService,
    decrypt_archive,
)
from app.models import AuditEvent, Document, ExportArchive
from app.runtime import LaunchConfig
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD, make_member

PASSPHRASE = "export-passphrase-2026"


def _seed_export_data(store, owner, project, dataset):
    documents = DocumentService(store)
    source_text = "机密预算为 38 万元: 只应出现在加密导出中。"
    submission = documents.import_document(
        owner["user"].id,
        dataset.id,
        filename="decision.md",
        media_type="text/markdown",
        text=source_text,
        title="年度决策原件",
    )
    documents.process_pending()
    detail = documents.get_document(owner["user"].id, submission.document["id"])
    chunk = detail["versions"][0]["chunks"][0]
    memory = MemoryService(store)
    preview = memory.preview_save(
        owner["user"].id,
        project_id=project.id,
        dataset_id=dataset.id,
        kind="decision",
        text="项目预算为 38 万元",
        fact_key="project.budget",
        source_chunk_id=chunk["id"],
    )
    memory.confirm_save(owner["user"].id, preview["preview_id"])
    return source_text, submission.document["id"], chunk["id"]


def test_export_roundtrips_encrypted_archive_and_fails_closed(store, owner, project, dataset):
    uid = owner["user"].id
    source_text, document_id, chunk_id = _seed_export_data(store, owner, project, dataset)
    service = EncryptedExportService(store)
    created = service.export_project(uid, project.id, passphrase=PASSPHRASE)
    export_id = created["export_id"]
    assert created["format_version"] == EXPORT_FORMAT
    assert created["algorithm"] == "AES-256-GCM"
    assert created["kdf"] == "scrypt"
    assert created["byte_size"] > 0
    assert len(created["content_sha256"]) == 64
    assert len(created["archive_sha256"]) == 64
    assert created["manifest_counts"]["documents"] >= 1
    assert created["manifest_counts"]["memories"] >= 1
    assert created["manifest_counts"]["source_mappings"] >= 1
    assert PASSPHRASE not in json.dumps(created, ensure_ascii=False)

    archive_path = store.data_dir / created["relative_path"]
    archive_bytes = archive_path.read_bytes()
    assert archive_path.parent.name == "exports"
    assert source_text.encode("utf-8") not in archive_bytes
    assert "项目预算为 38 万元".encode() not in archive_bytes
    assert "年度决策原件".encode() not in archive_bytes
    assert store.key not in archive_bytes
    header = json.loads(archive_bytes.decode("utf-8"))
    assert header["format"] == EXPORT_ARCHIVE_FORMAT
    assert header["kdf"]["name"] == "scrypt"
    assert base64.b64decode(header["kdf"]["salt"])
    assert base64.b64decode(header["nonce"])
    assert "ciphertext" in header and "content_sha256" in header

    with pytest.raises(DecryptionError):
        service.verify_export(uid, export_id, passphrase="wrong-passphrase-2026")
    with pytest.raises(DecryptionError):
        service.open_export(uid, export_id, passphrase="wrong-passphrase-2026")

    envelope = service.open_export(uid, export_id, passphrase=PASSPHRASE)
    assert envelope["format"] == EXPORT_FORMAT
    assert envelope["project"]["id"] == project.id
    assert "configuration" in envelope
    assert envelope["configuration"]
    documents = {item["id"]: item for item in envelope["originals"]}
    export_doc = documents[document_id]
    assert export_doc["title"] == "年度决策原件"
    restored_bytes = base64.b64decode(export_doc["versions"][0]["content_base64"])
    assert restored_bytes.decode("utf-8") == source_text
    assert len(export_doc["versions"][0]["content_hash"]) == 64
    memories = envelope["memories"]
    assert any(item["text"] == "项目预算为 38 万元" for item in memories)
    assert any(item["chunk_id"] == chunk_id for item in envelope["source_mappings"])
    assert all(
        "content_base64" in version
        for item in envelope["originals"]
        for version in item["versions"]
    )

    verified = service.verify_export(uid, export_id, passphrase=PASSPHRASE)
    assert verified["valid"] is True
    assert verified["content_sha256"] == created["content_sha256"]
    assert verified["verified_counts"]["documents"] == created["manifest_counts"]["documents"]

    tampered = bytearray(archive_bytes)
    marker = b'"ciphertext":"'
    position = tampered.find(marker) + len(marker)
    tampered[position] = ord("A") if tampered[position] != ord("A") else ord("B")
    with pytest.raises(DecryptionError):
        decrypt_archive(bytes(tampered), PASSPHRASE)
    archive_path.write_bytes(bytes(tampered))
    with pytest.raises(DecryptionError):
        service.verify_export(uid, export_id, passphrase=PASSPHRASE)

    with store.session() as db:
        row = db.get(ExportArchive, export_id)
        assert row is not None
        assert PASSPHRASE not in json.dumps(row.manifest_counts, ensure_ascii=False)
        audits = list(db.scalars(select(AuditEvent)))
        created_audit = [item for item in audits if item.action == "export.created"]
        assert len(created_audit) == 1
        detail = json.dumps(created_audit[0].detail or {}, ensure_ascii=False)
        assert source_text not in detail
        assert "项目预算为 38 万元" not in detail


def test_export_authorization_and_validation(store, owner, project, dataset):
    uid = owner["user"].id
    _seed_export_data(store, owner, project, dataset)
    service = EncryptedExportService(store)
    created = service.export_project(uid, project.id, passphrase=PASSPHRASE)
    member = make_member(store, uid, "export-member@dushu.test", "普通成员")["user"]
    with pytest.raises(ForbiddenError):
        service.export_project(member.id, project.id, passphrase=PASSPHRASE)
    with pytest.raises(ForbiddenError):
        service.list_exports(member.id)
    with pytest.raises(ForbiddenError):
        service.download_export(member.id, created["export_id"])
    with pytest.raises(ForbiddenError):
        service.verify_export(member.id, created["export_id"], passphrase=PASSPHRASE)
    with pytest.raises(ValidationError):
        service.export_project(uid, project.id, passphrase="short")
    with pytest.raises(NotFoundError):
        service.export_project(uid, "missing-project", passphrase=PASSPHRASE)
    listed = service.list_exports(uid, project_id=project.id)
    assert [item["export_id"] for item in listed] == [created["export_id"]]

    with store.session() as db:
        for doc in list(db.scalars(select(Document))):
            doc.status = "deleted"
    second = service.export_project(uid, project.id, passphrase=PASSPHRASE)
    envelope = service.open_export(uid, second["export_id"], passphrase=PASSPHRASE)
    assert second["manifest_counts"]["documents"] == 0
    assert envelope["originals"] == []


def test_http_export_routes_owner_only_and_encrypted_download(tmp_path):
    from sqlalchemy import select as sa_select

    data_dir = tmp_path / "export-e2e"
    data_dir.mkdir()
    launch_token = "step11a-export-launch-token-0123456789"
    launch = {"Authorization": f"Bearer {launch_token}"}
    app = create_app(LaunchConfig(token=launch_token, data_dir=data_dir))
    with TestClient(app) as client:
        init = client.post(
            "/onboarding/initialize",
            headers=launch,
            json={
                "owner_email": OWNER_EMAIL,
                "owner_password": OWNER_PASSWORD,
                "display_name": "所有者",
                "storage_mode": "local",
                "backup_dir": str(tmp_path / "backup"),
                "model_dir": str(tmp_path / "models"),
                "log_dir": str(tmp_path / "logs"),
            },
        )
        assert init.status_code == 200, init.text
        session_token = client.post(
            "/account/login",
            headers=launch,
            json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
        ).json()["session_token"]
        project = client.post(
            "/projects", headers=launch, json={"session_token": session_token, "name": "星图"}
        ).json()
        dataset = client.post(
            f"/projects/{project['id']}/datasets",
            headers=launch,
            json={"session_token": session_token, "display_name": "项目记录"},
        ).json()
        note = client.post(
            f"/datasets/{dataset['id']}/notes",
            headers=launch,
            json={
                "session_token": session_token,
                "title": "预算",
                "text": "星图项目预算为 18 万元。",
                "data_class": "L1",
            },
        )
        assert note.status_code == 200, note.text
        preview = client.post(
            "/memory/save-preview",
            headers=launch,
            json={
                "session_token": session_token,
                "project_id": project["id"],
                "dataset_id": dataset["id"],
                "kind": "decision",
                "text": "预算为 18 万元",
                "fact_key": "budget",
            },
        )
        assert preview.status_code == 200, preview.text
        confirm = client.post(
            f"/memory/previews/{preview.json()['preview_id']}/confirm",
            headers=launch,
            json={"session_token": session_token},
        )
        assert confirm.status_code == 200, confirm.text
        entry_id = confirm.json()["entry"]["id"]
        corrected = client.post(
            f"/memory/entries/{entry_id}/correct",
            headers=launch,
            json={
                "session_token": session_token,
                "new_text": "预算为 19 万元",
                "reason": "以最新确认为准",
            },
        )
        assert corrected.status_code == 200, corrected.text
        assert corrected.json()["entry"]["origin"] == "correction"

        created = client.post(
            "/exports",
            headers=launch,
            json={
                "session_token": session_token,
                "project_id": project["id"],
                "passphrase": PASSPHRASE,
            },
        )
        assert created.status_code == 200, created.text
        export_id = created.json()["export_id"]
        listed = client.get(
            "/exports",
            headers={**launch, "X-Dushu-Session": session_token},
            params={"project_id": project["id"]},
        )
        assert listed.status_code == 200
        downloaded = client.get(
            f"/exports/{export_id}/download",
            headers={**launch, "X-Dushu-Session": session_token},
        )
        assert downloaded.status_code == 200
        assert downloaded.content == (data_dir / created.json()["relative_path"]).read_bytes()
        verified = client.post(
            f"/exports/{export_id}/verify",
            headers=launch,
            json={"session_token": session_token, "passphrase": PASSPHRASE},
        )
        assert verified.status_code == 200 and verified.json()["valid"] is True
        bad = client.post(
            f"/exports/{export_id}/verify",
            headers=launch,
            json={"session_token": session_token, "passphrase": "wrong-passphrase-2026"},
        )
        assert bad.status_code == 500

    from app.storage import MetadataStore

    store = MetadataStore(data_dir=data_dir)
    try:
        with store.session() as db:
            assert db.scalar(sa_select(ExportArchive.id)) == export_id
    finally:
        store.close()
