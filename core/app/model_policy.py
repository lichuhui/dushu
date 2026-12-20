"""Privacy-aware model routing policy and metadata-only egress audit (Step 04).

The gateway decides between local and cloud routes for each request using the
request's data class (L1/L2/L3), the configured policy, and a one-time consent
for cloud calls.  It never stores or logs the query body, evidence body, or
model output: only metadata (class, route, model, authorization, evidence
count, request id, outcome) is persisted or emitted.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import uuid4

from app.errors import (
    CloudRouteDeniedError,
    ConsentRequiredError,
    ModelUnavailableError,
    UnauthorizedError,
    ValidationError,
)
from app.models import User
from app.storage import MetadataStore, record_audit

DATA_CLASSES = ("L1", "L2", "L3")
ROUTES = ("local", "cloud")
MAX_EVIDENCE_BLOCKS = 8
DEFAULT_MAX_BLOCK_CHARS = 1200


@dataclass(frozen=True)
class GatewayPolicy:
    """Operational switches owned by the privacy settings / onboarding."""

    local_model_ready: bool = False
    cloud_route_enabled: bool = False
    l1_cloud_authorized: bool = False
    model_name: str = "local-default"


@dataclass(frozen=True)
class EvidenceBlock:
    evidence_id: str
    text: str
    data_class: str = "L2"
    source_id: str | None = None


@dataclass(frozen=True)
class CloudConsent:
    """Per-request consent for a cloud call (must match user, request, class)."""

    consent_id: str
    user_id: str
    request_id: str
    data_class: str
    granted: bool = True


@dataclass(frozen=True)
class ModelRequest:
    request_id: str
    data_class: str
    route: str
    query: str
    evidence: list[EvidenceBlock] = field(default_factory=list)
    consent: CloudConsent | None = None


@dataclass(frozen=True)
class InferenceResult:
    request_id: str
    route: str
    model: str
    text: str
    evidence_count: int


class ModelBackend(Protocol):
    async def generate(
        self,
        *,
        route: str,
        model: str,
        query: str,
        evidence: list[dict[str, str]],
        request_id: str,
    ) -> str: ...


def _validate_class(data_class: str) -> str:
    if data_class not in DATA_CLASSES:
        raise ValidationError("data_class must be one of L1, L2, L3")
    return data_class


def _validate_route(route: str) -> str:
    if route not in ROUTES:
        raise ValidationError("route must be 'local' or 'cloud'")
    return route


def decide_route(
    *,
    user_id: str,
    data_class: str,
    requested_route: str,
    request_id: str,
    policy: GatewayPolicy,
    consent: CloudConsent | None = None,
) -> str:
    """Return the effective route or raise an actionable policy error."""

    _validate_class(data_class)
    _validate_route(requested_route)
    if requested_route == "local":
        if not policy.local_model_ready:
            raise ModelUnavailableError(
                "本地模型尚未就绪. 请到「模型与隐私」安装或加载本地模型; "
                "资料管理, 权限等非 AI 功能不受影响. "
            )
        return "local"

    if data_class == "L3":
        raise CloudRouteDeniedError(
            "L3 高敏资料永不出本机, 已拒绝云端模型路由. 请切换到本地模型或改为本地处理. "
        )
    if not policy.cloud_route_enabled:
        raise CloudRouteDeniedError(
            "云端模型路由未启用. 请在「模型与隐私」中显式开启并授权后再试. "
        )
    if data_class == "L1":
        if not policy.l1_cloud_authorized:
            raise ConsentRequiredError(
                "L1 资料使用云端模型需要先在隐私设置中授权; 未授权时不会发送任何资料. "
            )
        return "cloud"
    # L2: per-request explicit consent bound to this user, request and class.
    if (
        consent is None
        or not consent.granted
        or consent.user_id != user_id
        or consent.request_id != request_id
        or consent.data_class != data_class
    ):
        raise ConsentRequiredError(
            "L2 私人资料使用云端模型需要逐次授权; 本次请求未获得有效同意, 已保持本地处理. "
        )
    return "cloud"


def build_evidence_payload(
    evidence: list[EvidenceBlock],
    *,
    route: str,
    max_blocks: int = MAX_EVIDENCE_BLOCKS,
    max_block_chars: int = DEFAULT_MAX_BLOCK_CHARS,
) -> list[dict[str, str]]:
    """Build the minimum evidence payload: capped blocks, capped text, no extra metadata."""

    _validate_route(route)
    if max_blocks < 1 or max_block_chars < 1:
        raise ValidationError("evidence limits must be positive")
    selected = evidence[:max_blocks]
    payload: list[dict[str, str]] = []
    for block in selected:
        _validate_class(block.data_class)
        if route == "cloud" and block.data_class == "L3":
            raise CloudRouteDeniedError("L3 证据块不能进入云端模型请求")
        text = " ".join(block.text.split())[:max_block_chars]
        item = {"evidence_id": block.evidence_id, "text": text}
        if route == "local":
            # Local payload carries the source id for citation mapping; cloud gets the minimum.
            item["source_id"] = block.source_id or ""
        payload.append(item)
    return payload


class ModelGateway:
    """Policy-enforcing gateway with metadata-only egress auditing."""

    def __init__(
        self,
        store: MetadataStore,
        *,
        policy: GatewayPolicy | None = None,
        backend: ModelBackend | None = None,
    ) -> None:
        self.store = store
        self.policy = policy or GatewayPolicy()
        self.backend = backend

    def _active_user(self, user_id: str) -> User:
        if not isinstance(user_id, str) or not user_id.strip():
            raise UnauthorizedError("an authenticated user is required for model calls")
        with self.store.session() as db:
            user = db.get(User, user_id)
            if user is None or user.disabled:
                raise UnauthorizedError("unknown or disabled user")
            db.expunge(user)
            return user

    def _audit(
        self,
        user_id: str,
        request: ModelRequest,
        *,
        route: str,
        outcome: str,
        authorized: bool,
        evidence_count: int,
        error_category: str | None = None,
    ) -> None:
        detail: dict[str, object] = {
            "data_class": request.data_class,
            "route": route,
            "model": self.policy.model_name,
            "authorized": authorized,
            "evidence_count": evidence_count,
            "request_id": request.request_id,
            "status": outcome,
        }
        if error_category is not None:
            detail["error_category"] = error_category
        with self.store.session() as db:
            record_audit(
                db,
                actor_user_id=user_id,
                action="gateway.egress",
                target_type="model_request",
                target_id=request.request_id,
                outcome=outcome,
                detail=detail,
            )

    async def infer(self, user_id: str, request: ModelRequest) -> InferenceResult:
        user = self._active_user(user_id)
        if not isinstance(request.request_id, str) or not request.request_id.strip():
            raise ValidationError("request_id is required")
        if not isinstance(request.query, str):
            raise ValidationError("query must be text")
        try:
            _validate_class(request.data_class)
            _validate_route(request.route)
        except ValidationError:
            raise

        try:
            route = decide_route(
                user_id=user.id,
                data_class=request.data_class,
                requested_route=request.route,
                request_id=request.request_id,
                policy=self.policy,
                consent=request.consent,
            )
        except (CloudRouteDeniedError, ConsentRequiredError, ModelUnavailableError) as exc:
            self._audit(
                user.id,
                request,
                route=request.route,
                outcome="denied",
                authorized=False,
                evidence_count=0,
                error_category=exc.code,
            )
            raise

        try:
            payload = build_evidence_payload(request.evidence, route=route)
        except CloudRouteDeniedError as exc:
            self._audit(
                user.id,
                request,
                route=route,
                outcome="denied",
                authorized=False,
                evidence_count=0,
                error_category=exc.code,
            )
            raise

        if route == "cloud" and self.backend is None:
            self._audit(
                user.id,
                request,
                route=route,
                outcome="denied",
                authorized=True,
                evidence_count=len(payload),
                error_category="model_unavailable",
            )
            raise ModelUnavailableError(
                "云端模型客户端尚未配置, 未发起任何外部请求. 请先在设置中配置或改用本地模型. "
            )

        # Record the allowed egress decision before dispatch; metadata only, never the body.
        self._audit(
            user.id,
            request,
            route=route,
            outcome="allowed",
            authorized=True,
            evidence_count=len(payload),
        )
        if self.backend is None:
            raise ModelUnavailableError(
                "本地模型尚未加载, 未执行推理. 请到「模型与隐私」加载本地模型. "
            )
        text = await self.backend.generate(
            route=route,
            model=self.policy.model_name,
            query=request.query,
            evidence=payload,
            request_id=request.request_id,
        )
        return InferenceResult(
            request_id=request.request_id,
            route=route,
            model=self.policy.model_name,
            text=text,
            evidence_count=len(payload),
        )


def new_request_id() -> str:
    return str(uuid4())


def gateway_log_metadata(
    request: ModelRequest, *, route: str, outcome: str, evidence_count: int
) -> dict[str, Any]:
    """The only gateway fields allowed in application logs (no body/content)."""

    return {
        "event": "gateway.inference",
        "request_id": request.request_id,
        "data_class": request.data_class,
        "route": route,
        "outcome": outcome,
        "evidence_count": evidence_count,
    }
