"""Policy and component-state unit tests for Step 04 (routing, consent, downloads)."""

from __future__ import annotations

import asyncio
import hashlib

import pytest
from sqlalchemy import select

from app.errors import (
    CloudRouteDeniedError,
    ConsentRequiredError,
    DownloadCancelledError,
    ModelDownloadError,
    ModelUnavailableError,
    UnauthorizedError,
)
from app.model_components import (
    ModelComponent,
    component_status,
    download_component,
    load_state,
)
from app.model_policy import (
    CloudConsent,
    EvidenceBlock,
    GatewayPolicy,
    ModelGateway,
    ModelRequest,
    build_evidence_payload,
    decide_route,
)


class FakeModelBackend:
    def __init__(self, reply: str = "模型回复正文-绝密-3a9c") -> None:
        self.reply = reply
        self.calls: list[dict] = []

    async def generate(self, *, route, model, query, evidence, request_id):
        self.calls.append(
            {
                "route": route,
                "model": model,
                "query": query,
                "evidence": evidence,
                "request_id": request_id,
            }
        )
        return self.reply


POLICY = GatewayPolicy(
    local_model_ready=True,
    cloud_route_enabled=True,
    l1_cloud_authorized=True,
    model_name="test-model",
)


def _request(**overrides) -> ModelRequest:
    base = {
        "request_id": "req-1",
        "data_class": "L2",
        "route": "cloud",
        "query": "查询正文-绝密-query",
        "evidence": [
            EvidenceBlock(
                evidence_id="e1",
                text="命中的原文块-绝密-body",
                data_class="L2",
                source_id="doc-1",
            )
        ],
        "consent": CloudConsent(
            consent_id="c1",
            user_id="u1",
            request_id="req-1",
            data_class="L2",
            granted=True,
        ),
    }
    base.update(overrides)
    return ModelRequest(**base)


def test_l3_cloud_route_is_hard_denied_even_with_consent_and_policy():
    consent = CloudConsent("c1", "u1", "req-l3", "L3", True)
    with pytest.raises(CloudRouteDeniedError) as exc:
        decide_route(
            user_id="u1",
            data_class="L3",
            requested_route="cloud",
            request_id="req-l3",
            policy=POLICY,
            consent=consent,
        )
    assert "L3" in exc.value.message and "永不出" in exc.value.message


def test_l3_cloud_denial_audits_metadata_without_body_and_never_calls_backend(store, owner):
    backend = FakeModelBackend()
    gateway = ModelGateway(store, policy=POLICY, backend=backend)
    request = _request(
        request_id="req-l3",
        data_class="L3",
        consent=CloudConsent("c3", owner["user"].id, "req-l3", "L3", True),
        evidence=[EvidenceBlock("e3", "L3 绝密正文-不能出站", "L3", "doc-3")],
    )
    with pytest.raises(CloudRouteDeniedError):
        asyncio.run(gateway.infer(owner["user"].id, request))
    assert backend.calls == []
    with store.session() as db:
        events = list(
            db.scalars(select(__import__("app.models", fromlist=["AuditEvent"]).AuditEvent))
        )
    egress = [event for event in events if event.action == "gateway.egress"]
    assert len(egress) == 1
    detail = egress[0].detail
    assert egress[0].outcome == "denied"
    assert detail["data_class"] == "L3"
    assert detail["error_category"] == "cloud_route_denied"
    assert detail["authorized"] is False
    assert "query" not in detail and "text" not in detail
    assert "绝密正文" not in str(detail) and "查询正文" not in str(detail)
    assert "绝密正文".encode() not in store.db_path.read_bytes()


def test_l2_cloud_requires_matching_per_request_consent(store, owner):
    uid = owner["user"].id
    backend = FakeModelBackend()
    gateway = ModelGateway(store, policy=POLICY, backend=backend)

    base = _request(request_id="req-2", consent=None)
    for consent in (
        None,
        CloudConsent("c1", uid, "req-2", "L2", granted=False),
        CloudConsent("c1", "other-user", "req-2", "L2", granted=True),
        CloudConsent("c1", uid, "different-request", "L2", granted=True),
        CloudConsent("c1", uid, "req-2", "L1", granted=True),
    ):
        request = ModelRequest(
            request_id="req-2",
            data_class="L2",
            route="cloud",
            query=base.query,
            evidence=base.evidence,
            consent=consent,
        )
        with pytest.raises(ConsentRequiredError):
            asyncio.run(gateway.infer(uid, request))
    assert backend.calls == []

    allowed = ModelRequest(
        request_id="req-2",
        data_class="L2",
        route="cloud",
        query="查询正文-秘密",
        evidence=base.evidence,
        consent=CloudConsent("c-ok", uid, "req-2", "L2", granted=True),
    )
    result = asyncio.run(gateway.infer(uid, allowed))
    assert result.route == "cloud" and result.evidence_count == 1
    assert len(backend.calls) == 1
    call = backend.calls[0]
    assert call["route"] == "cloud"
    # Minimum-evidence payload: only evidence id + clipped text, no source metadata.
    assert call["evidence"] == [{"evidence_id": "e1", "text": "命中的原文块-绝密-body"}]


def test_l1_cloud_needs_owner_authorization_and_local_absence_is_actionable(store, owner):
    uid = owner["user"].id
    no_l1 = GatewayPolicy(
        local_model_ready=False, cloud_route_enabled=True, l1_cloud_authorized=False
    )
    with pytest.raises(ConsentRequiredError):
        decide_route(
            user_id=uid,
            data_class="L1",
            requested_route="cloud",
            request_id="req-l1",
            policy=no_l1,
        )
    assert (
        decide_route(
            user_id=uid,
            data_class="L1",
            requested_route="cloud",
            request_id="req-l1",
            policy=POLICY,
        )
        == "cloud"
    )

    no_model = GatewayPolicy(local_model_ready=False, cloud_route_enabled=False)
    with pytest.raises(ModelUnavailableError) as exc:
        decide_route(
            user_id=uid,
            data_class="L2",
            requested_route="local",
            request_id="req-local",
            policy=no_model,
        )
    assert "非 AI" in exc.value.message and "模型与隐私" in exc.value.message

    # Local route with a ready model works without cloud consent.
    assert (
        decide_route(
            user_id=uid,
            data_class="L2",
            requested_route="local",
            request_id="req-local",
            policy=POLICY,
        )
        == "local"
    )

    # L2 defaults to local when the caller does not request cloud: no consent is needed.
    backend = FakeModelBackend()
    local_gateway = ModelGateway(
        store,
        policy=GatewayPolicy(local_model_ready=True, cloud_route_enabled=False),
        backend=backend,
    )
    request = _request(request_id="req-default", route="local", consent=None)
    result = asyncio.run(local_gateway.infer(uid, request))
    assert result.route == "local" and len(backend.calls) == 1
    assert backend.calls[0]["evidence"][0]["source_id"] == "doc-1"


def test_evidence_payload_is_capped_minimized_and_l3_never_leaves():
    blocks = [
        EvidenceBlock(f"e{i}", f"  文本  {i}  " + "长" * 80, "L2", f"doc-{i}") for i in range(12)
    ]
    payload = build_evidence_payload(blocks, route="cloud", max_blocks=8, max_block_chars=20)
    assert len(payload) == 8
    assert set(payload[0]) == {"evidence_id", "text"}
    assert len(payload[0]["text"]) == 20
    assert payload[0]["text"].startswith("文本 0")
    local_payload = build_evidence_payload(blocks[:2], route="local", max_block_chars=20)
    assert set(local_payload[0]) == {"evidence_id", "text", "source_id"}

    with pytest.raises(CloudRouteDeniedError):
        build_evidence_payload([EvidenceBlock("x", "高敏正文", "L3", "doc-x")], route="cloud")


def test_cloud_without_client_fails_closed_and_audits(store, owner):
    gateway = ModelGateway(store, policy=POLICY, backend=None)
    request = ModelRequest(
        request_id="req-no-client",
        data_class="L1",
        route="cloud",
        query="普通查询",
        evidence=[EvidenceBlock("e1", "普通资料", "L1", "doc-1")],
    )
    with pytest.raises(ModelUnavailableError):
        asyncio.run(gateway.infer(owner["user"].id, request))
    from app.models import AuditEvent

    with store.session() as db:
        event = db.scalar(select(AuditEvent).where(AuditEvent.action == "gateway.egress"))
    assert event is not None and event.outcome == "denied"
    assert event.detail["error_category"] == "model_unavailable"
    assert event.detail["authorized"] is True  # policy allowed, but no client was dispatched


def test_gateway_requires_real_authenticated_user(store, owner):
    gateway = ModelGateway(store, policy=POLICY, backend=FakeModelBackend())
    request = _request(request_id="req-anon", route="local", consent=None)
    with pytest.raises(UnauthorizedError):
        asyncio.run(gateway.infer("", request))
    with pytest.raises(UnauthorizedError):
        asyncio.run(gateway.infer("no-such-user", request))


def test_model_component_download_cancel_resume_integrity_and_usable_state(tmp_path):
    payload = b"model-binary-" + (b"0123456789abcdef" * 8192)
    digest = hashlib.sha256(payload).hexdigest()
    source = tmp_path / "source.bin"
    source.write_bytes(payload)
    component = ModelComponent(
        component_id="chat-small",
        display_name="对话小模型",
        role="chat",
        filename="chat-small.bin",
        size_bytes=len(payload),
        sha256=digest,
        source_url=str(source),
    )
    dest = tmp_path / "models"
    state_dir = tmp_path / "state"

    progress: list[tuple[int, int]] = []

    def cancel_after_first_chunk(done: int, total: int) -> None:
        progress.append((done, total))
        if done >= 64 * 1024 and len(progress) == 1:
            raise DownloadCancelledError("test cancel")

    with pytest.raises(DownloadCancelledError):
        download_component(
            component,
            dest_dir=dest,
            state_dir=state_dir,
            progress_callback=cancel_after_first_chunk,
            chunk_size=64 * 1024,
        )
    cancelled_state = load_state(state_dir, "chat-small")
    assert cancelled_state["status"] == "cancelled"
    assert cancelled_state["usable"] is False
    assert 0 < cancelled_state["bytes_downloaded"] < len(payload)
    assert component_status(component, dest_dir=dest, state_dir=state_dir)["usable"] is False
    assert (dest / "chat-small.bin.part").exists()

    progress.clear()
    state = download_component(
        component,
        dest_dir=dest,
        state_dir=state_dir,
        progress_callback=lambda d, t: progress.append((d, t)),
        chunk_size=16 * 1024,
    )
    assert state["status"] == "ready" and state["usable"] is True
    assert state["bytes_downloaded"] == component.size_bytes == len(payload)
    assert (dest / "chat-small.bin").read_bytes() == payload
    assert not (dest / "chat-small.bin.part").exists()
    assert progress and progress[-1] == (len(payload), len(payload))
    assert all(done <= total for done, total in progress)
    assert component_status(component, dest_dir=dest, state_dir=state_dir)["usable"] is True

    # A corrupted installed file is detected and never reported ready.
    (dest / "chat-small.bin").write_bytes(b"corrupted")
    status = component_status(component, dest_dir=dest, state_dir=state_dir)
    assert status["usable"] is False and status["status"] == "failed"
    assert status["error_category"] == "integrity_failed"

    # Bad digest: download is discarded and marked failed.
    bad = ModelComponent(
        component_id="bad",
        display_name="坏组件",
        role="chat",
        filename="bad.bin",
        size_bytes=len(payload),
        sha256="0" * 64,
        source_url=str(source),
    )
    with pytest.raises(ModelDownloadError) as exc:
        download_component(bad, dest_dir=dest, state_dir=state_dir)
    assert "SHA-256" in str(exc.value)
    bad_state = load_state(state_dir, "bad")
    assert bad_state["status"] == "failed" and bad_state["error_category"] == "integrity_failed"
    assert not (dest / "bad.bin").exists() and not (dest / "bad.bin.part").exists()

    # Missing source gives an actionable Chinese error, not a crash.
    missing = ModelComponent(
        component_id="missing",
        display_name="缺失",
        role="chat",
        filename="missing.bin",
        size_bytes=10,
        sha256="a" * 64,
        source_url=str(tmp_path / "nope.bin"),
    )
    with pytest.raises(ModelDownloadError) as missing_exc:
        download_component(missing, dest_dir=dest, state_dir=state_dir)
    assert "不存在" in str(missing_exc.value)
