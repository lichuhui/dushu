"""HTTP E2E for Step 05: persistent import, versions, source reads, retry and isolation."""

from __future__ import annotations

import hashlib

from fastapi.testclient import TestClient

from app.main import create_app
from app.runtime import LaunchConfig
from tests.conftest import MEMBER_PASSWORD, OWNER_EMAIL, OWNER_PASSWORD

LAUNCH_TOKEN = "step05-e2e-launch-token-0123456789abcdefgh"


def test_import_version_source_mapping_and_isolation_over_http(tmp_path):
    data_dir = tmp_path / "e2e-data"
    data_dir.mkdir()
    app = create_app(LaunchConfig(token=LAUNCH_TOKEN, data_dir=data_dir))
    launch = {"Authorization": f"Bearer {LAUNCH_TOKEN}"}

    with TestClient(app) as client:
        init = client.post(
            "/onboarding/initialize",
            headers=launch,
            json={
                "owner_email": OWNER_EMAIL,
                "owner_password": OWNER_PASSWORD,
                "display_name": "林知远",
                "storage_mode": "local",
                "backup_dir": str(tmp_path / "backup"),
                "model_dir": str(tmp_path / "models"),
                "log_dir": str(tmp_path / "logs"),
            },
        )
        assert init.status_code == 200, init.text
        login = client.post(
            "/account/login",
            headers=launch,
            json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
        )
        assert login.status_code == 200, login.text
        session = login.json()["session_token"]
        auth = {**launch, "X-Dushu-Session": session}

        assert client.get("/projects").status_code == 401
        project = client.post(
            "/projects", headers=launch, json={"session_token": session, "name": "个人研究"}
        )
        assert project.status_code == 200, project.text
        project_id = project.json()["id"]
        dataset = client.post(
            f"/projects/{project_id}/datasets",
            headers=launch,
            json={"session_token": session, "display_name": "项目资料"},
        )
        assert dataset.status_code == 200, dataset.text
        dataset_id = dataset.json()["id"]
        other_dataset = client.post(
            f"/projects/{project_id}/datasets",
            headers=launch,
            json={"session_token": session, "display_name": "另一数据集"},
        ).json()["id"]

        listing = client.get("/projects", headers=auth)
        assert listing.status_code == 200
        assert listing.json()["projects"][0]["datasets"][0]["id"] == dataset_id

        note = client.post(
            f"/datasets/{dataset_id}/notes",
            headers=launch,
            json={
                "session_token": session,
                "title": "会议笔记",
                "text": "第一段持久内容。\n\n第二段持久内容。",
                "data_class": "L1",
            },
        )
        assert note.status_code == 200, note.text
        note_payload = note.json()
        assert note_payload["duplicate"] is False
        doc_id = note_payload["document"]["id"]
        assert any(
            entry["id"] == doc_id
            for entry in client.get(f"/datasets/{dataset_id}/documents", headers=auth).json()[
                "documents"
            ]
        )
        job_id = note_payload["job"]["id"]
        job = client.get(f"/jobs/{job_id}", headers=auth)
        assert job.status_code == 200
        assert job.json()["stage"] == "ready", job.json()

        upload_bytes = "# 版本一\n\n这是原始 Markdown 文件内容。".encode()
        uploaded = client.post(
            f"/datasets/{dataset_id}/documents/import",
            headers=launch,
            data={"session_token": session, "data_class": "L1", "title": "原始文档"},
            files={"file": ("notes.md", upload_bytes, "text/markdown")},
        )
        assert uploaded.status_code == 200, uploaded.text
        uploaded_payload = uploaded.json()
        upload_doc_id = uploaded_payload["document"]["id"]
        base_hash = uploaded_payload["version"]["content_hash"]
        assert base_hash == hashlib.sha256(upload_bytes).hexdigest()

        duplicate = client.post(
            f"/datasets/{dataset_id}/documents/import",
            headers=launch,
            data={"session_token": session, "data_class": "L1"},
            files={"file": ("copy.md", upload_bytes, "text/markdown")},
        )
        assert duplicate.status_code == 200
        assert duplicate.json()["duplicate"] is True
        assert duplicate.json()["document"]["id"] == upload_doc_id

        detail = client.get(f"/documents/{upload_doc_id}", headers=auth)
        assert detail.status_code == 200, detail.text
        detail_json = detail.json()
        assert detail_json["status"] == "ready"
        chunks = detail_json["versions"][0]["chunks"]
        assert chunks
        chunk = chunks[0]
        assert "text" not in chunk
        resolved = client.get(f"/chunks/{chunk['id']}", headers=auth)
        assert resolved.status_code == 200
        span = resolved.json()
        assert span["document_id"] == upload_doc_id and span["version"] == 1
        source = upload_bytes.decode()[span["start_offset"] : span["end_offset"]]
        assert source.strip() and not source.startswith("\ufeff")
        chunk_text = client.get(f"/chunks/{chunk['id']}/source", headers=auth)
        assert chunk_text.status_code == 200 and chunk_text.json()["text"] == source
        original = client.get(f"/documents/{upload_doc_id}/versions/1/original", headers=auth)
        assert original.status_code == 200
        assert original.content == upload_bytes

        # A stale base hash is rejected with 409 and no new version.
        stale = client.post(
            f"/documents/{upload_doc_id}/versions",
            headers=launch,
            data={"session_token": session, "base_hash": "0" * 64, "data_class": "L1"},
            files={"file": ("stale.md", b"stale edit", "text/markdown")},
        )
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "stale_base_hash"

        new_bytes = "# 版本二\n\n这是更新后的 Markdown 内容。".encode()
        updated = client.post(
            f"/documents/{upload_doc_id}/versions",
            headers=launch,
            data={"session_token": session, "base_hash": base_hash, "data_class": "L1"},
            files={"file": ("notes-v2.md", new_bytes, "text/markdown")},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["version"]["version"] == 2
        after = client.get(f"/documents/{upload_doc_id}", headers=auth).json()
        assert after["current_version"] == 2
        assert [version["version"] for version in after["versions"]] == [1, 2]
        assert (
            client.get(f"/documents/{upload_doc_id}/versions/1/original", headers=auth).content
            == upload_bytes
        )
        assert (
            client.get(f"/documents/{upload_doc_id}/versions/2/original", headers=auth).content
            == new_bytes
        )

        # Secret and unsupported files are refused with actionable codes.
        secret = client.post(
            f"/datasets/{dataset_id}/documents/import",
            headers=launch,
            data={"session_token": session},
            files={"file": ("secret.txt", b"password: hunter2", "text/plain")},
        )
        assert secret.status_code == 422
        assert secret.json()["error"]["code"] == "secret_detected"
        bad = client.post(
            f"/datasets/{dataset_id}/documents/import",
            headers=launch,
            data={"session_token": session},
            files={"file": ("tool.exe", b"MZ", "application/octet-stream")},
        )
        assert bad.status_code == 422
        assert bad.json()["error"]["code"] == "unsupported_format"

        # Dataset isolation: no documents or jobs leak into another dataset.
        other_docs = client.get(f"/datasets/{other_dataset}/documents", headers=auth)
        assert other_docs.status_code == 200 and other_docs.json()["documents"] == []
        other_jobs = client.get(f"/datasets/{other_dataset}/jobs", headers=auth)
        assert other_jobs.status_code == 200 and other_jobs.json()["jobs"] == []

        # A different local account cannot read the owner's dataset.
        created = client.post(
            "/account/members",
            headers=launch,
            json={
                "session_token": session,
                "email": "second@dushu.test",
                "password": MEMBER_PASSWORD,
                "display_name": "第二账号",
            },
        )
        assert created.status_code == 200, created.text
        member_login = client.post(
            "/account/login",
            headers=launch,
            json={"email": "second@dushu.test", "password": MEMBER_PASSWORD},
        )
        member_auth = {**launch, "X-Dushu-Session": member_login.json()["session_token"]}
        assert client.get(f"/documents/{upload_doc_id}", headers=member_auth).status_code == 403
        assert client.get(f"/chunks/{chunk['id']}", headers=member_auth).status_code == 403
        denied = client.post(
            f"/datasets/{dataset_id}/notes",
            headers=launch,
            json={
                "session_token": member_login.json()["session_token"],
                "title": "越权笔记",
                "text": "不应被写入",
            },
        )
        assert denied.status_code == 403

        jobs = client.get(f"/datasets/{dataset_id}/jobs", headers=auth).json()["jobs"]
        assert {entry["stage"] for entry in jobs} == {"ready"}
