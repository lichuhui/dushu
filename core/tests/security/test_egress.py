"""Security evidence: egress policy, per-request consent and metadata-only audit (Step 04)."""

from __future__ import annotations

import asyncio
import json

import pytest
from sqlalchemy import select

from app import auth
from app.errors import (
    CloudRouteDeniedError,
    ConsentRequiredError,
    ModelUnavailableError,
    UnauthorizedError,
)
from app.model_policy import (
    CloudConsent,
    EvidenceBlock,
    GatewayPolicy,
    ModelGateway,
    ModelRequest,
)
from app.models import AuditEvent, User
from app.permissions import PermissionService
from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD

QUERY_SECRET = "查询秘密-3f8b2d"
EVIDENCE_SECRET = "证据原文秘密-a17c9e"
OUTPUT_SECRET = "模型输出秘密-5b22e1"


class EchoBackend:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def generate(self, *, route, model, query, evidence, request_id):
        self.calls.append({"route": route, "query": query, "evidence": evidence})
        return OUTPUT_SECRET


def _gateway(store, **policy_overrides):
    policy = GatewayPolicy(
        local_model_ready=True,
        cloud_route_enabled=True,
        l1_cloud_authorized=True,
        model_name="cloud-test",
        **policy_overrides,
    )
    return ModelGateway(store, policy=policy, backend=EchoBackend())


def _request(owner_id: str, **overrides) -> ModelRequest:
    base = {
        "request_id": "egress-1",
        "data_class": "L1",
        "route": "cloud",
        "query": QUERY_SECRET,
        "evidence": [
            EvidenceBlock("ev-1", EVIDENCE_SECRET, "L1", "doc-secret-source"),
            EvidenceBlock("ev-2", "附带片段", "L1", "doc-2"),
        ],
    }
    base.update(overrides)
    return ModelRequest(**base)


def test_cloud_egress_audit_is_metadata_only_and_never_persists_bodies(store, owner):
    owner_id = owner["user"].id
    gateway = _gateway(store)
    request = _request(owner_id)
    result = asyncio.run(gateway.infer(owner_id, request))
    assert result.route == "cloud" and result.text == OUTPUT_SECRET
    assert result.evidence_count == 2
    assert len(gateway.backend.calls) == 1
    sent = gateway.backend.calls[0]
    assert sent["route"] == "cloud"
    assert sent["evidence"] == [
        {"evidence_id": "ev-1", "text": EVIDENCE_SECRET},
        {"evidence_id": "ev-2", "text": "附带片段"},
    ]
    # No dataset IDs, user ids, source IDs or full documents in the cloud payload.

    with store.session() as db:
        events = list(db.scalars(select(AuditEvent).where(AuditEvent.action == "gateway.egress")))
    assert len(events) == 1
    event = events[0]
    assert event.outcome == "allowed"
    assert set(event.detail) == {
        "data_class",
        "route",
        "model",
        "authorized",
        "evidence_count",
        "request_id",
        "status",
    }
    assert event.detail == {
        "data_class": "L1",
        "route": "cloud",
        "model": "cloud-test",
        "authorized": True,
        "evidence_count": 2,
        "request_id": "egress-1",
        "status": "allowed",
    }
    serialized = json.dumps(event.detail, ensure_ascii=False)
    for secret in (QUERY_SECRET, EVIDENCE_SECRET, OUTPUT_SECRET, "doc-secret-source"):
        assert secret not in serialized
        assert secret.encode("utf-8") not in store.db_path.read_bytes()
    # No search-body history or unencrypted QA body tables exist in the metadata store.
    # Step 07 intentionally adds encrypted memory_session_messages for standard/learning
    # short-term QA; Step 09 adds encrypted task_messages for task threads. Secret bytes
    # are already asserted absent from the database above.
    with store.engine.connect() as connection:
        tables = [
            row[0]
            for row in connection.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        ]
    for name in tables:
        lowered = name.lower()
        assert "search_history" not in lowered
        if "message" in lowered:
            assert lowered in {"memory_session_messages", "task_messages"}
        assert "llm_output" not in lowered and "conversation" not in lowered


def test_l3_egress_is_denied_and_audited_without_dispatch(store, owner):
    owner_id = owner["user"].id
    gateway = _gateway(store)
    request = _request(
        owner_id,
        request_id="egress-l3",
        data_class="L3",
        evidence=[EvidenceBlock("ev-l3", EVIDENCE_SECRET, "L3", "doc-l3")],
        consent=CloudConsent("c-l3", owner_id, "egress-l3", "L3", True),
    )
    with pytest.raises(CloudRouteDeniedError):
        asyncio.run(gateway.infer(owner_id, request))
    assert gateway.backend.calls == []
    with store.session() as db:
        event = db.scalar(select(AuditEvent).where(AuditEvent.action == "gateway.egress"))
    assert event.outcome == "denied"
    assert event.detail["error_category"] == "cloud_route_denied"
    assert event.detail["authorized"] is False
    assert EVIDENCE_SECRET not in json.dumps(event.detail, ensure_ascii=False)


def test_mixed_l3_evidence_cannot_ride_an_l2_cloud_request(store, owner):
    owner_id = owner["user"].id
    gateway = _gateway(store)
    request = _request(
        owner_id,
        request_id="egress-mixed",
        data_class="L2",
        evidence=[EvidenceBlock("ev-mixed", EVIDENCE_SECRET, "L3", "doc-l3")],
        consent=CloudConsent("c-mixed", owner_id, "egress-mixed", "L2", True),
    )
    with pytest.raises(CloudRouteDeniedError):
        asyncio.run(gateway.infer(owner_id, request))
    assert gateway.backend.calls == []


def test_l2_cloud_without_consent_is_denied_and_not_sent(store, owner):
    owner_id = owner["user"].id
    gateway = _gateway(store)
    request = _request(owner_id, request_id="egress-l2", data_class="L1", consent=None)
    request = ModelRequest(
        request_id="egress-l2",
        data_class="L2",
        route="cloud",
        query=QUERY_SECRET,
        evidence=[EvidenceBlock("ev-2", EVIDENCE_SECRET, "L2", "doc-2")],
        consent=None,
    )
    with pytest.raises(ConsentRequiredError):
        asyncio.run(gateway.infer(owner_id, request))
    assert gateway.backend.calls == []
    with store.session() as db:
        event = db.scalar(select(AuditEvent).where(AuditEvent.action == "gateway.egress"))
    assert event.outcome == "denied"
    assert event.detail["error_category"] == "consent_required"


def test_local_capable_management_works_without_any_model(store):
    service = PermissionService(store)
    owner = auth.bootstrap_owner(
        store, email=OWNER_EMAIL, password=OWNER_PASSWORD, display_name="所有者"
    )
    project = service.create_project(owner.id, "无模型也可管理")
    dataset = service.create_dataset(owner.id, project_id=project.id, display_name="资料")
    assert project.id and dataset.id
    gateway = ModelGateway(
        store,
        policy=GatewayPolicy(local_model_ready=False, cloud_route_enabled=False),
        backend=None,
    )
    with pytest.raises(ModelUnavailableError):
        asyncio.run(
            gateway.infer(
                owner.id,
                ModelRequest(
                    request_id="no-model",
                    data_class="L2",
                    route="local",
                    query="管理功能不依赖模型",
                ),
            )
        )
    # Management data is still readable and the service layer is alive.
    with store.session() as db:
        assert db.get(User, owner.id) is not None


def test_revoked_or_disabled_user_cannot_trigger_egress(store, owner):
    owner_id = owner["user"].id
    gateway = _gateway(store)
    with store.session() as db:
        user = db.get(User, owner_id)
        user.disabled = True
    with pytest.raises(UnauthorizedError):
        asyncio.run(gateway.infer(owner_id, _request(owner_id)))
    assert gateway.backend.calls == []
