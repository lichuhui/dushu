"""Health/auth contract for the core service (ENV-003, ENV-004, COL-006).

The desktop shell shows "ready" based on this endpoint, so the tests care most about the
cases where the service must refuse to look healthy.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import VERSION, create_app
from app.runtime import DataDirInUse, DataDirLock, LaunchConfig, LaunchConfigError

TOKEN = "step02-launch-token-0123456789abcdef"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def launch_config(data_dir, **overrides) -> LaunchConfig:
    values = {"token": TOKEN, "data_dir": data_dir}
    values.update(overrides)
    return LaunchConfig(**values)


def test_launch_config_rejects_missing_or_short_token(tmp_path):
    with pytest.raises(LaunchConfigError, match="DUSHU_LAUNCH_TOKEN"):
        LaunchConfig.from_env({"DUSHU_DATA_DIR": str(tmp_path)})
    with pytest.raises(LaunchConfigError, match="DUSHU_LAUNCH_TOKEN"):
        LaunchConfig.from_env({"DUSHU_DATA_DIR": str(tmp_path), "DUSHU_LAUNCH_TOKEN": "short"})


def test_launch_config_defaults_to_loopback_and_refuses_public_bind(tmp_path):
    config = LaunchConfig.from_env({"DUSHU_DATA_DIR": str(tmp_path), "DUSHU_LAUNCH_TOKEN": TOKEN})
    assert config.host == "127.0.0.1"
    assert config.port == 0, "the port must be ephemeral, never a fixed constant"

    with pytest.raises(LaunchConfigError, match="loopback"):
        LaunchConfig.from_env(
            {
                "DUSHU_DATA_DIR": str(tmp_path),
                "DUSHU_LAUNCH_TOKEN": TOKEN,
                "DUSHU_BIND_HOST": "0.0.0.0",
            }
        )


def test_launch_config_requires_an_existing_data_directory(tmp_path):
    missing = tmp_path / "nope"
    with pytest.raises(LaunchConfigError, match="does not exist"):
        LaunchConfig.from_env({"DUSHU_DATA_DIR": str(missing), "DUSHU_LAUNCH_TOKEN": TOKEN})


def test_health_is_unreachable_without_the_launch_token(tmp_path):
    with TestClient(create_app(launch_config(tmp_path))) as client:
        assert client.get("/health").status_code == 401
        assert client.get("/health", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.get("/version").status_code == 401


def test_unauthorized_response_leaks_no_hint(tmp_path):
    with TestClient(create_app(launch_config(tmp_path))) as client:
        body = client.get("/health", headers={"Authorization": "Bearer wrong"}).json()
        assert body == {"detail": "unauthorized"}
        assert TOKEN not in str(body)


def test_health_reports_ready_only_while_the_data_dir_lock_is_held(tmp_path):
    with TestClient(create_app(launch_config(tmp_path))) as client:
        response = client.get("/health", headers=AUTH)
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "ok"
        assert payload["version"] == VERSION
        assert payload["checks"]["data_dir_lock"] == "held"
        # Step 03 initializes and migrates the core-owned metadata database before serving.
        assert payload["checks"]["metadata_store"] == "ready"
        assert (tmp_path / "metadata.db").is_file()
        # The lock must not disappear while the request is being served.
        assert (tmp_path / ".core.lock").is_file()


def test_second_service_for_the_same_data_dir_fails_to_start(tmp_path):
    holder = DataDirLock(tmp_path)
    holder.acquire()
    try:
        with pytest.raises(DataDirInUse), TestClient(create_app(launch_config(tmp_path))):
            pass
    finally:
        holder.release()

    # Once the holder is gone the directory accepts a new owner.
    with TestClient(create_app(launch_config(tmp_path))) as client:
        assert client.get("/health", headers=AUTH).status_code == 200
