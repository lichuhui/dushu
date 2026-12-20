"""A11: real model component catalog, registration, download progress and usable state."""

from __future__ import annotations

import hashlib

from fastapi.testclient import TestClient

from app.main import create_app
from app.model_components import load_catalog_components
from app.runtime import LaunchConfig
from tests.conftest import MEMBER_PASSWORD, make_member

TOKEN = "model-catalog-launch-token-2026"


def test_default_catalog_is_non_empty_and_exposes_sizes():
    components = load_catalog_components("C:/nonexistent-data-dir")
    assert len(components) >= 2
    ids = {item.component_id for item in components}
    assert {"minilm-config", "minilm-tokenizer"} <= ids
    for item in components:
        assert item.size_bytes > 0
        assert len(item.sha256) == 64
        assert item.source_url.startswith(("http://", "https://", "file://")) or item.source_url


def test_model_component_api_lists_registers_downloads_and_persists_usable_state(tmp_path):
    data_dir = tmp_path / "catalog-api"
    data_dir.mkdir()
    headers = {"Authorization": f"Bearer {TOKEN}"}
    payload = b"local-model-binary-" + (b"abcdef0123456789" * 4096)
    digest = hashlib.sha256(payload).hexdigest()
    source_file = tmp_path / "registered-model.bin"
    source_file.write_bytes(payload)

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

        initial = client.get("/models/components", headers=session_headers)
        assert initial.status_code == 200
        listed = initial.json()["components"]
        assert len(listed) >= 2
        config = next(item for item in listed if item["component_id"] == "minilm-config")
        assert config["size_bytes"] == 612
        assert config["state"]["usable"] is False

        register_payload = {
            "session_token": session,
            "component_id": "local-chat",
            "display_name": "本地对话模型",
            "role": "chat",
            "filename": "local-chat.bin",
            "size_bytes": len(payload),
            "sha256": digest,
            "source_url": str(source_file),
        }
        registered = client.post(
            "/models/components/register", headers=headers, json=register_payload
        )
        assert registered.status_code == 200
        assert registered.json()["component"]["size_bytes"] == len(payload)
        assert registered.json()["component"]["state"]["usable"] is False

        download = client.post(
            "/models/components/local-chat/download",
            headers=headers,
            json={"session_token": session},
        )
        assert download.status_code == 200
        assert download.json()["started"] is True

        refreshed = client.get("/models/components", headers=session_headers).json()
        component = next(
            item for item in refreshed["components"] if item["component_id"] == "local-chat"
        )
        assert component["state"]["usable"] is True
        assert component["state"]["bytes_downloaded"] == len(payload)
        assert component["state"]["status"] == "ready"
        assert refreshed["local_model_usable"] is True

        privacy = client.get("/privacy/summary", headers=session_headers)
        assert privacy.status_code == 200
        privacy_components = privacy.json()["components"]
        assert any(
            item["component_id"] == "local-chat" and item["state"]["usable"]
            for item in privacy_components
        )

        # Not-running cancel is a truthful false, unknown id is 404.
        cancel = client.post(
            "/models/components/local-chat/cancel",
            headers=headers,
            json={"session_token": session},
        )
        assert cancel.status_code == 200
        assert cancel.json()["cancelled"] is False
        missing = client.post(
            "/models/components/no-such/cancel",
            headers=headers,
            json={"session_token": session},
        )
        assert missing.status_code == 404

        # Non-owner cannot register components.
        owner_id = init.json()["owner_id"]
        member = make_member(
            store=client.app.state.metadata_store,
            owner_id=owner_id,
            email="model-member@dushu.test",
            display_name="模型成员",
        )
        assert member["user"].email == "model-member@dushu.test"
        member_login = client.post(
            "/account/login",
            headers=headers,
            json={"email": "model-member@dushu.test", "password": MEMBER_PASSWORD},
        ).json()
        denied = client.post(
            "/models/components/register",
            headers=headers,
            json={**register_payload, "session_token": member_login["session_token"]},
        )
        assert denied.status_code == 403

    # Catalog file persists the registered component for the next process start.
    persisted = load_catalog_components(data_dir)
    assert any(item.component_id == "local-chat" for item in persisted)


def test_register_rejects_unsupported_source_scheme_and_bad_filename(tmp_path):
    data_dir = tmp_path / "catalog-invalid"
    data_dir.mkdir()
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
        base = {
            "session_token": session,
            "component_id": "bad-source",
            "display_name": "坏组件",
            "role": "chat",
            "filename": "bad.bin",
            "size_bytes": 10,
            "sha256": "a" * 64,
        }
        ftp = client.post(
            "/models/components/register",
            headers=headers,
            json={**base, "source_url": "ftp://example.invalid/model.bin"},
        )
        assert ftp.status_code == 422
        traversal = client.post(
            "/models/components/register",
            headers=headers,
            json={
                **base,
                "source_url": "https://example.invalid/model.bin",
                "filename": "../x.bin",
            },
        )
        assert traversal.status_code == 422
