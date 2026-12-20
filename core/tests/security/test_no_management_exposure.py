"""LAN adapter exposes only an allowlist and never Cognee/FastAPI management surfaces."""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.errors import LanDisabledError
from app.lan import LAN_ALLOWED_PATHS, LanServer, LanSettings, probe_lan_host
from app.main import create_app
from app.runtime import LaunchConfig
from tests.conftest import MEMBER_PASSWORD

FORBIDDEN_PATHS = (
    "/openapi.json",
    "/docs",
    "/redoc",
    "/api/v1",
    "/cognee",
    "/cognee/api/v1/datasets",
    "/api/v1/permissions",
    "/datasets",
    "/memory/overview",
    "/account/login",
    "/members",
    "/lan",
    "/lan/management",
)


def _unverified():
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


def _request(url: str, method: str = "GET", body: bytes | None = None):
    request = urllib.request.Request(url, data=body, method=method)
    try:
        with urllib.request.urlopen(request, timeout=3, context=_unverified()) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def test_lan_adapter_allowlist_blocks_every_management_path(store):
    settings = LanSettings(enabled=True, bind_host="127.0.0.1", port=0)
    with LanServer(settings, store, cert_dir=store.data_dir / "lan-exposure-cert") as server:
        assert set(LAN_ALLOWED_PATHS) == {"/lan/health", "/lan/me"}
        for path in FORBIDDEN_PATHS:
            status, body = _request(server.base_url + path)
            assert status == 404, path
            payload = json.loads(body.decode("utf-8"))
            assert payload["error"] == "not_found"
        for path in ("/lan/health", "/lan/me", "/openapi.json", "/cognee"):
            status, _ = _request(server.base_url + path, method="POST", body=b"{}")
            assert status == 404
        health_status, health_body = _request(server.base_url + "/lan/health")
        assert health_status == 200
        assert json.loads(health_body)["host_online"] is True
        # Health response contains no secrets or route inventory.
        assert b"cognee" not in health_body.lower()
        assert b"password" not in health_body.lower()


def test_loopback_api_disables_openapi_and_has_no_management_proxy(tmp_path):
    token = "exposure-check-launch-token-2026"
    data_dir = tmp_path / "api"
    data_dir.mkdir()
    app = create_app(LaunchConfig(token=token, data_dir=data_dir))
    assert app.openapi_url is None
    assert app.docs_url is None
    assert app.redoc_url is None
    routes = {getattr(route, "path", "") for route in app.routes}
    assert all("cognee" not in path.lower() for path in routes)
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        for path in ("/openapi.json", "/docs", "/redoc", "/cognee"):
            assert client.get(path, headers=headers).status_code == 404
        # LAN settings default off and owner-only.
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
        session_token = login["session_token"]
        status = client.get("/lan/settings", headers={**headers, "X-Dushu-Session": session_token})
        assert status.status_code == 200
        body = status.json()
        assert body["enabled"] is False
        assert body["default_enabled"] is False
        assert body["state"] == "disabled"
        assert body["presence"]["available"] is False
        # Non-owner cannot toggle LAN.
        member = auth.create_member(
            store=app.state.metadata_store,
            actor_user_id=init.json()["owner_id"],
            email="member@dushu.test",
            password=MEMBER_PASSWORD,
            display_name="普通成员",
        )
        assert member.email == "member@dushu.test"
        member_login = client.post(
            "/account/login",
            headers=headers,
            json={"email": "member@dushu.test", "password": MEMBER_PASSWORD},
        ).json()
        denied = client.patch(
            "/lan/settings",
            headers=headers,
            json={"session_token": member_login["session_token"], "enabled": True},
        )
        assert denied.status_code == 403


def test_probe_reports_offline_for_unreachable_https_endpoint():
    result = probe_lan_host("https://127.0.0.1:1", timeout=0.3)
    assert result["available"] is False
    assert result["host_online"] is False
    assert result["state"] == "host_offline"


def test_lan_server_cannot_start_while_disabled(store):
    server = LanServer(LanSettings(), store)
    with pytest.raises(LanDisabledError):
        server.start()
    assert server.running is False
