"""A45 signed update API and combined rollback consistency for permissions/tasks/index/ledger."""

from __future__ import annotations

import base64
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.deletion import DeletionService
from app.documents import DocumentService
from app.main import create_app
from app.models import (
    AclGrant,
    DeletionReceipt,
    Document,
    DocumentChunk,
    DocumentVersion,
    Task,
    TaskMessage,
    User,
)
from app.runtime import LaunchConfig
from app.storage import MetadataStore
from app.tasks import TaskService
from app.update import UpdateFailedRolledBack, UpdateService
from tests.conftest import MEMBER_PASSWORD, make_member
from tests.integration.test_update import PINS, _make_bundle

TOKEN = "update-api-launch-token-2026"


def test_update_api_exposes_config_verifies_signature_and_applies(tmp_path, monkeypatch):
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    bundle, _ = _make_bundle(tmp_path, private)
    monkeypatch.setenv("DUSHU_UPDATE_PUBLIC_KEY", base64.b64encode(public).decode("ascii"))
    monkeypatch.setenv("DUSHU_UPDATE_PINS", json.dumps(PINS))

    data_dir = tmp_path / "update-api"
    data_dir.mkdir()
    active_app = tmp_path / "active-app"
    active_app.mkdir()
    (active_app / "old.txt").write_text("old", encoding="utf-8")
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(create_app(LaunchConfig(token=TOKEN, data_dir=data_dir))) as client:
        init = client.post(
            "/onboarding/initialize",
            headers=headers,
            json={
                "owner_email": "owner@dushu.test",
                "owner_password": "Owner-passphrase-2026!",
                "display_name": "所有者",
            },
        )
        assert init.status_code == 200
        login = client.post(
            "/account/login",
            headers=headers,
            json={"email": "owner@dushu.test", "password": "Owner-passphrase-2026!"},
        ).json()
        session = login["session_token"]
        session_headers = {**headers, "X-Dushu-Session": session}
        config = client.get("/updates/config", headers=session_headers)
        assert config.status_code == 200
        assert config.json()["signature_configured"] is True
        assert config.json()["pinned_versions"] == PINS

        verified = client.post(
            "/updates/verify",
            headers=headers,
            json={"session_token": session, "bundle_dir": str(bundle)},
        )
        assert verified.status_code == 200
        assert verified.json()["verified"] is True

        # Tampering with the signature prevents installation and leaves the app untouched.
        bad_bundle, _ = _make_bundle(tmp_path, private, version="1.9.9")
        manifest_path = bad_bundle / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        signature = bytearray(base64.b64decode(manifest["signature"]))
        signature[0] ^= 0xFF
        manifest["signature"] = base64.b64encode(bytes(signature)).decode("ascii")
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        rejected = client.post(
            "/updates/verify",
            headers=headers,
            json={"session_token": session, "bundle_dir": str(bad_bundle)},
        )
        assert rejected.status_code == 409
        rejected_apply = client.post(
            "/updates/apply",
            headers=headers,
            json={
                "session_token": session,
                "bundle_dir": str(bad_bundle),
                "active_app_dir": str(active_app),
            },
        )
        assert rejected_apply.status_code == 409
        assert (active_app / "old.txt").read_text(encoding="utf-8") == "old"
        assert not (active_app / "payload.txt").exists()

        applied = client.post(
            "/updates/apply",
            headers=headers,
            json={
                "session_token": session,
                "bundle_dir": str(bundle),
                "active_app_dir": str(active_app),
            },
        )
        assert applied.status_code == 200
        body = applied.json()
        assert body["applied"] is True
        assert body["version"] == "1.2.0"
        assert (active_app / "payload.txt").read_bytes() == b"new application payload"
        assert (active_app / "old.txt").read_text(encoding="utf-8") == "old"

        # Members cannot inspect or apply updates.
        member = make_member(
            store=client.app.state.metadata_store,
            owner_id=init.json()["owner_id"],
            email="update-member@dushu.test",
            display_name="更新成员",
        )
        assert member["user"].email == "update-member@dushu.test"
        member_login = client.post(
            "/account/login",
            headers=headers,
            json={"email": "update-member@dushu.test", "password": MEMBER_PASSWORD},
        ).json()
        denied = client.get(
            "/updates/config",
            headers={**headers, "X-Dushu-Session": member_login["session_token"]},
        )
        assert denied.status_code == 403


def _state_snapshot(store: MetadataStore) -> dict[str, object]:
    with store.session() as db:
        return {
            "users": db.scalar(select(func.count()).select_from(User)),
            "grants": sorted(
                (row.user_id, row.dataset_id, tuple(row.permissions or []))
                for row in db.scalars(select(AclGrant)).all()
            ),
            "tasks": [
                (row.id, row.title, row.status, row.version)
                for row in db.scalars(select(Task).order_by(Task.id)).all()
            ],
            "messages": [
                (row.id, row.kind, row.content)
                for row in db.scalars(select(TaskMessage).order_by(TaskMessage.id)).all()
            ],
            "documents": [
                (row.id, row.title, row.status, row.current_version)
                for row in db.scalars(select(Document).order_by(Document.id)).all()
            ],
            "versions": db.scalar(select(func.count()).select_from(DocumentVersion)),
            "chunks": db.scalar(select(func.count()).select_from(DocumentChunk)),
            "deletions": [
                (row.id, row.status, json.dumps(row.stages, ensure_ascii=False, sort_keys=True))
                for row in db.scalars(select(DeletionReceipt).order_by(DeletionReceipt.id)).all()
            ],
        }


def test_failed_update_rolls_back_permissions_tasks_index_and_deletion_ledger(
    store, service, owner, project, dataset, tmp_path
):
    uid = owner["user"].id
    documents = DocumentService(store)
    first = documents.import_document(
        uid,
        dataset.id,
        filename="rollback-keep.md",
        media_type="text/markdown",
        text="回滚后仍应保留的资料正文和索引切片。",
        title="保留资料",
    )
    documents.process_pending()
    second = documents.import_document(
        uid,
        dataset.id,
        filename="rollback-delete.md",
        media_type="text/markdown",
        text="将被删除并进入删除台账的资料。",
        title="删除资料",
    )
    documents.process_pending()
    DeletionService(store).request_delete(uid, second.document["id"])

    member = make_member(store, uid, "rollback-member@dushu.test", "回滚成员")
    service.grant(uid, dataset.id, member["user"].id, role_template="read_only")
    tasks = TaskService(store)
    draft = tasks.create_draft(
        uid,
        project_id=project.id,
        text="请回滚成员整理资料",
        idempotency_key="rollback-draft",
    )
    confirmed = tasks.confirm_draft(
        uid,
        draft["id"],
        idempotency_key="rollback-confirm",
        explicit_authorized=True,
    )
    tasks.post_message(
        uid,
        confirmed["task"]["id"],
        content="回滚前消息",
        idempotency_key="rollback-message",
    )
    before = _state_snapshot(store)
    assert before["chunks"] >= 1
    assert before["deletions"]
    assert before["grants"]

    private = Ed25519PrivateKey.generate()
    bundle, public = _make_bundle(tmp_path, private, target_revision=store.schema_revision())
    active_app = tmp_path / "app-rollback-full"
    active_app.mkdir()
    (active_app / "old.txt").write_text("old application", encoding="utf-8")
    backup_dir = tmp_path / "backups"
    update = UpdateService(store, backup_dir=backup_dir)

    def fail_after_swap() -> None:
        raise RuntimeError("simulated migration failure after swap")

    with pytest.raises(UpdateFailedRolledBack) as caught:
        update.apply_update(
            uid,
            bundle,
            public_key=public,
            active_app_dir=active_app,
            pinned_versions=PINS,
            after_swap_hook=fail_after_swap,
        )
    result = caught.value.result
    assert result["rolled_back"] is True
    assert result["storage_restored"] is True
    assert (active_app / "old.txt").is_file()
    assert not (active_app / "payload.txt").exists()
    assert _state_snapshot(store) == before
    assert first.document["id"] in {item[0] for item in before["documents"]}
