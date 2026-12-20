"""Onboarding E2E acceptance evidence for Step 04 (real persisted store, disposable dirs)."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import onboarding
from app.errors import CloudRouteDeniedError, ModelUnavailableError
from app.main import create_app
from app.model_policy import CloudConsent, EvidenceBlock, GatewayPolicy, ModelGateway, ModelRequest
from app.models import AuditEvent
from app.permissions import PermissionService
from app.runtime import LaunchConfig
from app.storage import MetadataStore
from tests.conftest import MEMBER_PASSWORD, OWNER_EMAIL, OWNER_PASSWORD

LAUNCH_TOKEN = "step04-e2e-launch-token-0123456789abcdef"


def test_owner_setup_switching_no_model_management_and_egress_boundary(tmp_path):
    data_dir = tmp_path / "e2e-data"
    data_dir.mkdir()
    app = create_app(LaunchConfig(token=LAUNCH_TOKEN, data_dir=data_dir))
    launch = {"Authorization": f"Bearer {LAUNCH_TOKEN}"}

    with TestClient(app) as client:
        assert client.get("/onboarding/status", headers=launch).json() == {"initialized": False}

        started = time.monotonic()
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
        setup_elapsed = time.monotonic() - started
        assert init.status_code == 200, init.text
        assert setup_elapsed < 60, f"setup + storage self-test took {setup_elapsed:.1f}s"
        payload = init.json()
        assert payload["initialized"] is True
        assert payload["storage_self_test"]["ok"] is True
        assert payload["storage_self_test"]["duration_ms"] < 60_000
        assert payload["storage_mode"] == "local"
        assert payload["cloud_route_enabled"] is False
        assert payload["local_model_ready"] is False
        # No model is configured yet: the UI/API must report unusable, never claim offline QA.
        assert payload["model_self_test"]["usable"] is False
        for directory in payload["directories"].values():
            assert directory and Path(directory).is_dir()

        owner_login = client.post(
            "/account/login",
            headers=launch,
            json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
        )
        assert owner_login.status_code == 200
        owner_session = owner_login.json()["session_token"]
        assert owner_login.json()["user"]["is_owner"] is True

        privacy = client.get(
            "/privacy/summary", headers={**launch, "X-Dushu-Session": owner_session}
        )
        assert privacy.status_code == 200
        summary = privacy.json()
        assert summary["storage_mode"] == "local"
        assert summary["cloud_route_enabled"] is False
        assert summary["l1_cloud_authorized"] is False
        assert summary["local_model_usable"] is False
        component_ids = {item["component_id"] for item in summary["components"]}
        assert {"minilm-config", "minilm-tokenizer"} <= component_ids

        created = client.post(
            "/account/members",
            headers=launch,
            json={
                "session_token": owner_session,
                "email": "second@dushu.test",
                "password": MEMBER_PASSWORD,
                "display_name": "第二账号",
            },
        )
        assert created.status_code == 200
        assert created.json()["email"] == "second@dushu.test"

        # Same-device switch revokes the previous session and isolates the new account.
        to_second = client.post(
            "/account/switch",
            headers=launch,
            json={
                "previous_token": owner_session,
                "email": "second@dushu.test",
                "password": MEMBER_PASSWORD,
            },
        )
        assert to_second.status_code == 200
        second_session = to_second.json()["session_token"]
        assert to_second.json()["user"]["is_owner"] is False
        assert (
            client.get(
                "/privacy/summary", headers={**launch, "X-Dushu-Session": owner_session}
            ).status_code
            == 401
        )
        # A non-owner can read the privacy summary but cannot change owner-only settings.
        assert (
            client.get(
                "/privacy/summary", headers={**launch, "X-Dushu-Session": second_session}
            ).status_code
            == 200
        )
        assert (
            client.patch(
                "/privacy/settings",
                headers=launch,
                json={"session_token": second_session, "storage_mode": "cloud_allowed"},
            ).status_code
            == 403
        )

        back_to_owner = client.post(
            "/account/switch",
            headers=launch,
            json={
                "previous_token": second_session,
                "email": OWNER_EMAIL,
                "password": OWNER_PASSWORD,
            },
        )
        assert back_to_owner.status_code == 200
        owner_id = back_to_owner.json()["user"]["id"]
        assert back_to_owner.json()["user"]["is_owner"] is True
        assert (
            client.get(
                "/privacy/summary", headers={**launch, "X-Dushu-Session": second_session}
            ).status_code
            == 401
        )

    # Core service released its data-directory lock on shutdown; reopen the same persisted data.
    store = MetadataStore(data_dir=data_dir)
    try:
        config = onboarding.load_space_config(data_dir)
        assert config is not None and config.storage_mode == "local"
        service = PermissionService(store)
        # Management works fully with no model installed/loaded.
        project = service.create_project(owner_id, "无模型也可用的管理")
        dataset = service.create_dataset(
            owner_id, project_id=project.id, display_name="项目资料", is_private=True
        )
        authorized = service.list_authorized_datasets(owner_id)
        authorized_ids = [item.id for item in authorized]
        assert dataset.id in authorized_ids
        # The second local account owns a private space and a submission inbox; the workspace
        # owner may read the inbox but never the member private dataset (Step 08).
        assert len(authorized_ids) == 2
        inboxes = [item for item in authorized if item.is_inbox]
        assert len(inboxes) == 1 and inboxes[0].owner_user_id != owner_id
        service.cache_evidence(owner_id, dataset.id, "管理问题", "管理证据")

        gateway = ModelGateway(
            store,
            policy=config.policy(),
            backend=None,
        )
        with pytest.raises(ModelUnavailableError):
            asyncio.run(
                gateway.infer(
                    owner_id,
                    ModelRequest(
                        request_id="e2e-local-no-model",
                        data_class="L2",
                        route="local",
                        query="NO_MODEL_QUERY_SECRET",
                        evidence=[EvidenceBlock("ev-1", "NO_MODEL_EVIDENCE_SECRET", "L2")],
                    ),
                )
            )
        # Management data remains intact after the unavailable-model request.
        assert service.get_cached_evidence(owner_id, dataset.id, "管理问题") == "管理证据"

        # Even if cloud routing is turned on, L3 is denied and audited without bodies.
        cloud_policy = GatewayPolicy(cloud_route_enabled=True, l1_cloud_authorized=True)
        cloud_gateway = ModelGateway(store, policy=cloud_policy, backend=None)
        with pytest.raises(CloudRouteDeniedError):
            asyncio.run(
                cloud_gateway.infer(
                    owner_id,
                    ModelRequest(
                        request_id="e2e-l3-cloud",
                        data_class="L3",
                        route="cloud",
                        query="L3_QUERY_SECRET",
                        evidence=[EvidenceBlock("ev-l3", "L3_EVIDENCE_SECRET", "L3")],
                        consent=CloudConsent("c-l3", owner_id, "e2e-l3-cloud", "L3", True),
                    ),
                )
            )
        with store.session() as db:
            events = list(
                db.scalars(select(AuditEvent).where(AuditEvent.action == "gateway.egress"))
            )
        assert events and events[-1].outcome == "denied"
        serialized = json.dumps(events[-1].detail, ensure_ascii=False)
        for secret in ("L3_QUERY_SECRET", "L3_EVIDENCE_SECRET"):
            assert secret not in serialized
            assert secret.encode("utf-8") not in store.db_path.read_bytes()
    finally:
        store.close()
