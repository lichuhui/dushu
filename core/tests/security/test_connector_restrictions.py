"""SEC-004 connector and import-source restrictions."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.connector_policy import ConnectorPolicyStore, list_supported_connectors
from app.documents import DocumentService
from app.errors import ConnectorRestrictedError, ForbiddenError, ValidationError
from app.main import create_app
from app.runtime import LaunchConfig
from tests.conftest import MEMBER_PASSWORD, make_member

TOKEN = "connector-policy-launch-token-2026"


def test_default_policy_allows_upload_only_and_rejects_url_database_and_cypher(store, owner):
    policy = ConnectorPolicyStore(store.data_dir)
    described = policy.describe()
    assert described["upload_import_enabled"] is True
    assert described["local_directory_allowlist"] == []
    assert described["arbitrary_url_enabled"] is False
    assert described["database_connections_enabled"] is False
    assert described["raw_cypher_enabled"] is False
    assert described["allowed_import_sources"] == ["upload"]
    assert {item["id"]: item["enabled"] for item in list_supported_connectors()} == {
        "upload": True,
        "local_directory": True,
        "url": False,
        "database": False,
        "cypher": False,
    }

    uid = owner["user"].id
    assert policy.authorize_import_source(store, uid, "upload")["allowed"] is True
    for source in ("url", "http", "https", "database", "sqlite", "cypher"):
        with pytest.raises(ConnectorRestrictedError):
            policy.authorize_import_source(store, uid, source, "https://example.invalid/x")
    with pytest.raises(ConnectorRestrictedError):
        policy.authorize_import_source(store, uid, "local_directory", str(store.data_dir))
    with pytest.raises(ValidationError):
        policy.authorize_import_source(store, uid, "ftp", "ftp://example.invalid/x")
    with pytest.raises(ConnectorRestrictedError):
        policy.reject_raw_cypher("MATCH (n) RETURN n")


def test_local_directory_allowlist_is_owner_managed_and_blocks_escape(store, owner, tmp_path):
    allowed = tmp_path / "allowed"
    nested = allowed / "nested"
    outside = tmp_path / "outside"
    nested.mkdir(parents=True)
    outside.mkdir()
    policy = ConnectorPolicyStore(store.data_dir)
    uid = owner["user"].id
    updated = policy.set_local_directory_allowlist(store, uid, [str(allowed)])
    assert updated["local_directory_allowlist"] == [str(allowed.resolve())]
    assert updated["arbitrary_url_enabled"] is False

    assert policy.authorize_import_source(store, uid, "local_directory", str(nested))["allowed"]
    with pytest.raises(ConnectorRestrictedError):
        policy.authorize_import_source(store, uid, "local_directory", str(outside))
    with pytest.raises(ConnectorRestrictedError):
        policy.authorize_import_source(
            store, uid, "local_directory", str(allowed / ".." / "outside")
        )
    with pytest.raises(ValidationError):
        policy.set_local_directory_allowlist(store, uid, ["relative/path"])
    with pytest.raises(ValidationError):
        policy.set_local_directory_allowlist(store, uid, [str(allowed.resolve().anchor)])
    with pytest.raises(ValidationError):
        policy.set_local_directory_allowlist(store, uid, [str(tmp_path / "missing")])

    member = make_member(store, uid, "connector-member@dushu.test", "连接器成员")
    with pytest.raises(ForbiddenError):
        policy.set_local_directory_allowlist(store, member["user"].id, [str(outside)])

    # The on-disk file can never turn on the permanently disabled classes.
    policy.path.write_text(
        json.dumps(
            {
                "upload_import_enabled": True,
                "local_directory_allowlist": [str(allowed.resolve())],
                "arbitrary_url_enabled": True,
                "database_connections_enabled": True,
                "raw_cypher_enabled": True,
            }
        ),
        encoding="utf-8",
    )
    reloaded = ConnectorPolicyStore(store.data_dir).describe()
    assert reloaded["arbitrary_url_enabled"] is False
    assert reloaded["database_connections_enabled"] is False
    assert reloaded["raw_cypher_enabled"] is False


def test_disabling_upload_import_is_enforced_by_document_service(store, owner, dataset):
    policy = ConnectorPolicyStore(store.data_dir)
    policy.path.write_text(
        json.dumps({"upload_import_enabled": False, "local_directory_allowlist": []}),
        encoding="utf-8",
    )
    service = DocumentService(store)
    with pytest.raises(ConnectorRestrictedError):
        service.import_document(
            owner["user"].id,
            dataset.id,
            filename="blocked.md",
            media_type="text/markdown",
            text="禁止导入时不应落盘",
        )


def test_connector_policy_api_exposes_defaults_and_owner_allowlist(tmp_path):
    data_dir = tmp_path / "connector-api"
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
        session_headers = {**headers, "X-Dushu-Session": session}

        policy = client.get("/connectors/policy", headers=session_headers)
        assert policy.status_code == 200
        body = policy.json()
        assert body["upload_import_enabled"] is True
        assert body["arbitrary_url_enabled"] is False
        assert body["database_connections_enabled"] is False
        assert body["raw_cypher_enabled"] is False

        allowed = tmp_path / "whitelisted"
        allowed.mkdir()
        patched = client.patch(
            "/connectors/policy",
            headers=headers,
            json={"session_token": session, "local_directory_allowlist": [str(allowed)]},
        )
        assert patched.status_code == 200
        assert patched.json()["local_directory_allowlist"] == [str(allowed.resolve())]

        denied = client.post(
            "/connectors/authorize",
            headers=headers,
            json={"session_token": session, "source_type": "url", "source_uri": "https://x.test/a"},
        )
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "connector_restricted"
        allowed_resp = client.post(
            "/connectors/authorize",
            headers=headers,
            json={
                "session_token": session,
                "source_type": "local_directory",
                "source_uri": str(allowed),
            },
        )
        assert allowed_resp.status_code == 200

        member = make_member(
            store=client.app.state.metadata_store,
            owner_id=init.json()["owner_id"],
            email="member@dushu.test",
            display_name="普通成员",
        )
        assert member["user"].email == "member@dushu.test"
        member_login = client.post(
            "/account/login",
            headers=headers,
            json={"email": "member@dushu.test", "password": MEMBER_PASSWORD},
        ).json()
        denied_patch = client.patch(
            "/connectors/policy",
            headers=headers,
            json={
                "session_token": member_login["session_token"],
                "local_directory_allowlist": [str(tmp_path)],
            },
        )
        assert denied_patch.status_code == 403
