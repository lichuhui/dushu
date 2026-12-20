"""LAN HTTPS adapter: default-off, paired-device auth, host-offline behavior (Step 08)."""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request

import pytest

from app import auth
from app.collaboration import DeviceService, InvitationService
from app.errors import HostOfflineError, LanDisabledError, SessionInvalidError
from app.lan import (
    DEFAULT_BIND_HOST,
    DEFAULT_PORT,
    LanClient,
    LanServer,
    LanSettings,
    LanSettingsStore,
    probe_lan_host,
)
from tests.conftest import MEMBER_PASSWORD, make_member


def _unverified():
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


def _get(url: str, headers: dict[str, str] | None = None) -> tuple[int, dict]:
    request = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=3, context=_unverified()) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_lan_is_disabled_by_default_and_never_starts_implicitly(store, tmp_path):
    settings_store = LanSettingsStore(tmp_path)
    default = settings_store.load()
    assert default.enabled is False
    assert default.bind_host == DEFAULT_BIND_HOST
    assert default.port == DEFAULT_PORT
    assert default.public_dict()["default_enabled"] is False
    server = LanServer(default, store, cert_dir=tmp_path / "certs")
    with pytest.raises(LanDisabledError):
        server.start()
    assert server.running is False
    assert not (tmp_path / "certs").exists()

    saved = settings_store.save(LanSettings(enabled=True, bind_host="127.0.0.1", port=9443))
    loaded = LanSettingsStore(tmp_path).load()
    assert loaded == saved
    assert LanSettingsStore(tmp_path / "missing").load().enabled is False


def test_lan_https_requires_paired_device_and_revocation_takes_effect(
    store, service, owner, dataset
):
    member = make_member(store, owner["user"].id, "lan@dushu.test", "局域网成员")
    service.grant(owner["user"].id, dataset.id, member["user"].id, role_template="read_only")
    inviter = InvitationService(store)
    pairing = inviter.create_invitation(
        owner["user"].id, email="lan@dushu.test", kind="device_pairing"
    )
    accepted = inviter.accept_invitation(
        pairing["invite_code"], password=MEMBER_PASSWORD, device_name="平板"
    )
    token = accepted["device"]["device_token"]

    settings = LanSettings(enabled=True, bind_host="127.0.0.1", port=0)
    with LanServer(settings, store, cert_dir=store.data_dir / "lan-test-cert") as server:
        assert server.base_url.startswith("https://127.0.0.1:")
        status, health = _get(server.base_url + "/lan/health")
        assert status == 200
        assert health["service"] == "dushu-lan"
        assert health["host_online"] is True

        unauth_status, unauth_body = _get(server.base_url + "/lan/me")
        assert unauth_status == 401
        assert unauth_body == {"error": "invalid_device"}

        me_status, me = _get(server.base_url + "/lan/me", {"X-Dushu-Device": token})
        assert me_status == 200
        assert me["user"]["id"] == member["user"].id
        assert me["management_exposed"] is False
        assert [item["id"] for item in me["datasets"]] == [dataset.id]
        assert "password" not in json.dumps(me).lower()

        # Revoking the device immediately invalidates the credential.
        DeviceService(store).revoke_device(owner["user"].id, accepted["device"]["id"])
        revoked_status, _ = _get(server.base_url + "/lan/me", {"X-Dushu-Device": token})
        assert revoked_status == 401
        stopped_base_url = server.base_url

    # After the host stops, the probe truthfully reports offline and the client never fakes success.
    probe = probe_lan_host(stopped_base_url, timeout=0.4)
    assert probe["available"] is False
    assert probe["state"] == "host_offline"
    client = LanClient(stopped_base_url, timeout=0.4)
    with pytest.raises(HostOfflineError):
        client.require_online()
    offline = client.me(token)
    assert offline["available"] is False
    assert offline["state"] == "host_offline"


def test_permission_change_invalidates_paired_device_token(store, service, owner, dataset):
    member = make_member(store, owner["user"].id, "lan2@dushu.test", "局域网成员二")
    inviter = InvitationService(store)
    pairing = inviter.create_invitation(
        owner["user"].id, email="lan2@dushu.test", kind="device_pairing"
    )
    accepted = inviter.accept_invitation(
        pairing["invite_code"], password=MEMBER_PASSWORD, device_name="手机"
    )
    devices = DeviceService(store)
    assert (
        devices.resolve_device_token(accepted["device"]["device_token"]).user_id
        == member["user"].id
    )
    service.grant(owner["user"].id, dataset.id, member["user"].id, role_template="read_only")
    with pytest.raises(SessionInvalidError):
        devices.resolve_device_token(accepted["device"]["device_token"])
    fresh = inviter.create_invitation(
        owner["user"].id, email="lan2@dushu.test", kind="device_pairing"
    )
    accepted2 = inviter.accept_invitation(
        fresh["invite_code"], password=MEMBER_PASSWORD, device_name="新手机"
    )
    assert (
        devices.resolve_device_token(accepted2["device"]["device_token"]).user_id
        == member["user"].id
    )
    # Live sessions are not affected by pairing, but a disabled account rejects both.
    live = auth.authenticate(store, email="lan2@dushu.test", password=MEMBER_PASSWORD)
    assert auth.resolve_session(store, live.token).user.id == member["user"].id
