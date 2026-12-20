"""Integration evidence for first-run onboarding, privacy settings, account switching (Step 04)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import auth, onboarding
from app.errors import (
    ConflictError,
    ForbiddenError,
    InsufficientDiskError,
    SessionInvalidError,
    ValidationError,
)
from app.main import create_app
from app.models import AuditEvent, User
from app.permissions import PermissionService
from app.runtime import LaunchConfig
from tests.conftest import MEMBER_PASSWORD, OWNER_EMAIL, OWNER_PASSWORD


def _initialize(store, **overrides):
    params = {
        "owner_email": OWNER_EMAIL,
        "owner_password": OWNER_PASSWORD,
        "display_name": "林知远",
        "storage_mode": "local",
    }
    params.update(overrides)
    return onboarding.initialize_space(store, **params)


def test_initialize_space_creates_owner_directories_selftests_and_audit(store):
    result = _initialize(store)
    config = result["config"]
    assert isinstance(config, onboarding.SpaceConfig)
    assert config.owner_display_name == "林知远"
    assert config.storage_mode == "local"
    assert config.cloud_route_enabled is False and config.l1_cloud_authorized is False
    assert config.local_model_ready is False
    for path in (config.data_dir, config.backup_dir, config.model_dir, config.log_dir):
        assert path and __import__("pathlib").Path(path).is_dir()
    assert onboarding.load_space_config(store.data_dir) == config
    assert result["compatibility"]["ok"] is True
    assert result["storage_self_test"]["ok"] is True
    assert result["storage_self_test"]["duration_ms"] >= 0
    assert result["model_self_test"]["usable"] is False
    assert "非 AI" in result["model_self_test"]["message"]
    with store.session() as db:
        users = list(db.scalars(select(User)))
        assert len(users) == 1 and users[0].is_owner and users[0].kind == "human"
        actions = [event.action for event in db.scalars(select(AuditEvent))]
    assert "onboarding.initialize" in actions

    # Initialization is one-time only; the owner logs in instead of re-initializing.
    with pytest.raises(ConflictError):
        _initialize(store)


def test_initialize_space_blocks_on_insufficient_disk_with_no_side_effects(store):
    with pytest.raises(InsufficientDiskError) as exc:
        _initialize(store, min_free_bytes=10**18)
    assert "磁盘" in exc.value.message
    assert onboarding.load_space_config(store.data_dir) is None
    with store.session() as db:
        assert db.scalar(select(func.count()).select_from(User)) == 0


def test_privacy_settings_round_trip_and_summary(store):
    config = _initialize(store)["config"]
    summary = onboarding.privacy_summary(store, config)
    assert summary["storage_mode"] == "local"
    assert summary["cloud_route_enabled"] is False
    assert summary["dataset_count"] == 0
    component_ids = {item["component_id"] for item in summary["components"]}
    assert {"minilm-config", "minilm-tokenizer"} <= component_ids
    assert summary["local_model_usable"] is False

    cloud = onboarding.update_privacy_settings(
        store,
        config,
        storage_mode="cloud_allowed",
        cloud_route_enabled=True,
        l1_cloud_authorized=True,
    )
    assert cloud.storage_mode == "cloud_allowed"
    assert cloud.cloud_route_enabled is True and cloud.l1_cloud_authorized is True
    assert onboarding.load_space_config(store.data_dir) == cloud
    policy = cloud.policy()
    assert policy.cloud_route_enabled is True and policy.l1_cloud_authorized is True
    assert policy.local_model_ready is False

    # Enabling cloud routing does not silently grant L1 cloud use; that is a separate switch.
    cloud_no_l1 = onboarding.update_privacy_settings(store, config, storage_mode="cloud_allowed")
    assert cloud_no_l1.cloud_route_enabled is True
    assert cloud_no_l1.l1_cloud_authorized is False
    cloud = onboarding.update_privacy_settings(store, cloud_no_l1, l1_cloud_authorized=True)

    # Back to local is a hard denial of cloud routing, not just a display label.
    local = onboarding.update_privacy_settings(
        store, cloud, storage_mode="local", cloud_route_enabled=True, l1_cloud_authorized=True
    )
    assert local.storage_mode == "local"
    assert local.cloud_route_enabled is False and local.l1_cloud_authorized is False
    assert onboarding.privacy_summary(store, local)["recent_events"]
    with store.session() as db:
        events = list(
            db.scalars(select(AuditEvent).where(AuditEvent.action == "privacy.settings.update"))
        )
    assert len(events) == 4


def test_cloud_provider_custom_model_and_auth_methods_are_encrypted(store):
    config = _initialize(store)["config"]
    custom = onboarding.update_privacy_settings(
        store,
        config,
        cloud_provider="公司内部模型网关",
        cloud_model="my-org/custom-model-v1",
        cloud_auth_method="api_key",
        cloud_api_key="sk-test-secret-value",
    )
    summary = onboarding.privacy_summary(store, custom)
    assert custom.cloud_provider == "公司内部模型网关"
    assert custom.cloud_model == "my-org/custom-model-v1"
    assert custom.cloud_auth_method == "api_key"
    assert summary["cloud_credential_configured"] is True
    assert "sk-test-secret-value" not in onboarding.config_path(store.data_dir).read_text("utf-8")
    credential_file = store.data_dir / "keys" / "cloud-credentials.json"
    assert credential_file.exists()
    assert "sk-test-secret-value" not in credential_file.read_text("utf-8")

    login = onboarding.update_privacy_settings(
        store,
        custom,
        cloud_auth_method="login",
        cloud_login_account="owner@example.com",
        cloud_login_password="provider-password",
    )
    assert login.cloud_auth_method == "login"
    assert login.cloud_login_account == "owner@example.com"
    assert onboarding.privacy_summary(store, login)["cloud_credential_configured"] is True
    assert "provider-password" not in credential_file.read_text("utf-8")

    cleared = onboarding.update_privacy_settings(store, login, clear_cloud_credentials=True)
    assert onboarding.privacy_summary(store, cleared)["cloud_credential_configured"] is False


def test_backup_directory_can_be_relocated(store, tmp_path):
    config = _initialize(store)["config"]
    target = tmp_path / "custom-backups"
    updated = onboarding.update_backup_directory(store, config, str(target))
    assert updated.backup_dir == str(target.resolve())
    assert target.is_dir()
    assert onboarding.load_space_config(store.data_dir).backup_dir == updated.backup_dir
    with store.session() as db:
        actions = [event.action for event in db.scalars(select(AuditEvent))]
    assert "storage.backup_dir.update" in actions
    with pytest.raises(ValidationError):
        onboarding.update_backup_directory(store, updated, "relative-backups")
    with pytest.raises(ValidationError):
        onboarding.update_backup_directory(store, updated, updated.data_dir)


def test_same_device_switch_isolates_sessions_private_projects_cache_namespaces(store):
    initialized = _initialize(store)
    owner = initialized["owner"]
    config = initialized["config"]
    owner_token = auth.authenticate(store, email=OWNER_EMAIL, password=OWNER_PASSWORD)
    service = PermissionService(store)
    project = service.create_project(owner.id, "所有者的私人项目")
    dataset = service.create_dataset(
        owner.id, project_id=project.id, display_name="私人资料", is_private=True
    )
    service.cache_evidence(owner.id, dataset.id, "q1", "所有者的缓存证据")

    other = onboarding.create_local_account(
        store,
        actor_user_id=owner.id,
        email="second@dushu.test",
        password=MEMBER_PASSWORD,
        display_name="第二账号",
    )
    # Independent account inherits nothing private.
    assert other.id != owner.id and other.is_owner is False
    assert service.list_authorized_datasets(other.id) == []
    with pytest.raises(ForbiddenError):
        service.authorize(other.id, dataset.id, "read")
    assert service.get_cached_evidence(other.id, dataset.id, "q1") is None

    # Switching logs out the previous session and starts an isolated one.
    second_token = onboarding.switch_account(
        store,
        previous_token=owner_token.token,
        email="second@dushu.test",
        password=MEMBER_PASSWORD,
    )
    with pytest.raises(SessionInvalidError):
        auth.resolve_session(store, owner_token.token)
    context = auth.resolve_session(store, second_token.token)
    assert context.user.id == other.id
    with pytest.raises(ForbiddenError):
        service.authorize(other.id, dataset.id, "read")
    assert service.get_cached_evidence(other.id, dataset.id, "q1") is None

    # Switching back requires the owner's credentials and returns a new session.
    owner_token_again = onboarding.switch_account(
        store,
        previous_token=second_token.token,
        email=OWNER_EMAIL,
        password=OWNER_PASSWORD,
    )
    with pytest.raises(SessionInvalidError):
        auth.resolve_session(store, second_token.token)
    assert auth.resolve_session(store, owner_token_again.token).user.id == owner.id
    assert service.get_cached_evidence(owner.id, dataset.id, "q1") == "所有者的缓存证据"

    assert onboarding.message_namespace(owner.id, "conv-1") != onboarding.message_namespace(
        other.id, "conv-1"
    )
    # Logout revokes; unknown tokens are a harmless no-op.
    assert onboarding.logout(store, owner_token_again.token) is True
    with pytest.raises(SessionInvalidError):
        auth.resolve_session(store, owner_token_again.token)
    assert onboarding.logout(store, "not-a-session") is False
    assert config.storage_mode == "local"


def test_typed_onboarding_and_privacy_api(tmp_path):
    data_dir = tmp_path / "api-data"
    data_dir.mkdir()
    config = LaunchConfig(token="launch-token-for-tests-abcdefghijklmnop", data_dir=data_dir)
    app = create_app(config)
    launch = {"Authorization": f"Bearer {config.token}"}
    with TestClient(app) as client:
        status = client.get("/onboarding/status", headers=launch)
        assert status.status_code == 200 and status.json() == {"initialized": False}

        init = client.post(
            "/onboarding/initialize",
            headers=launch,
            json={
                "owner_email": OWNER_EMAIL,
                "owner_password": OWNER_PASSWORD,
                "display_name": "林知远",
                "storage_mode": "local",
            },
        )
        assert init.status_code == 200
        payload = init.json()
        assert payload["initialized"] is True and payload["storage_mode"] == "local"
        assert payload["storage_self_test"]["ok"] is True
        assert payload["model_self_test"]["usable"] is False

        again = client.post(
            "/onboarding/initialize",
            headers=launch,
            json={
                "owner_email": OWNER_EMAIL,
                "owner_password": OWNER_PASSWORD,
                "display_name": "林知远",
            },
        )
        assert again.status_code == 409, again.text

        assert client.get("/privacy/summary", headers=launch).status_code == 401
        login = client.post(
            "/account/login",
            headers=launch,
            json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
        )
        assert login.status_code == 200
        owner_session = login.json()["session_token"]
        assert login.json()["user"]["is_owner"] is True
        assert (
            client.get(
                "/privacy/summary", headers={**launch, "X-Dushu-Session": owner_session}
            ).status_code
            == 200
        )

        patched = client.patch(
            "/privacy/settings",
            headers=launch,
            json={"session_token": owner_session, "storage_mode": "cloud_allowed"},
        )
        assert patched.status_code == 200
        assert patched.json()["cloud_route_enabled"] is True
        # L1 cloud authorization is a separate, explicit owner switch.
        assert patched.json()["l1_cloud_authorized"] is False

        created = client.post(
            "/account/members",
            headers=launch,
            json={
                "session_token": owner_session,
                "email": "member2@dushu.test",
                "password": MEMBER_PASSWORD,
                "display_name": "成员二",
            },
        )
        assert created.status_code == 200
        assert created.json()["email"] == "member2@dushu.test"
        assert created.json()["kind"] == "human"

        # A non-owner account cannot change privacy settings.
        other_login = client.post(
            "/account/login",
            headers=launch,
            json={"email": "member2@dushu.test", "password": MEMBER_PASSWORD},
        )
        other_session = other_login.json()["session_token"]
        forbidden = client.patch(
            "/privacy/settings",
            headers=launch,
            json={"session_token": other_session, "storage_mode": "local"},
        )
        assert forbidden.status_code == 403
        result = client.post(
            "/account/switch",
            headers=launch,
            json={
                "previous_token": other_session,
                "email": OWNER_EMAIL,
                "password": OWNER_PASSWORD,
            },
        )
        assert result.status_code == 200
        # Old token is now dead.
        assert (
            client.get(
                "/privacy/summary", headers={**launch, "X-Dushu-Session": other_session}
            ).status_code
            == 401
        )
        logout = client.post(
            "/account/logout",
            headers=launch,
            json={"session_token": result.json()["session_token"]},
        )
        assert logout.status_code == 200 and logout.json()["revoked"] is True

        preflight = client.options(
            "/privacy/summary",
            headers={
                "Origin": "http://tauri.localhost",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization,x-dushu-session",
            },
        )
        assert preflight.status_code in (200, 204)
        assert preflight.headers.get("access-control-allow-origin") == "http://tauri.localhost"
        foreign = client.options(
            "/privacy/summary",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )
        assert foreign.headers.get("access-control-allow-origin") is None
