"""Application API for the Dushu local core service.

Step 02 only needs a truthful health surface: it must never report ready while the data
directory lock is missing or the store is unusable, because the desktop shell shows
"ready" to the user from this response.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import threading
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import auth, onboarding
from app.answers import AnswerService, ContinuityService
from app.backup import BackupService
from app.collaboration import (
    DeviceService,
    InvitationService,
    MemberService,
)
from app.connector_policy import (
    ConnectorPolicyStore,
    list_supported_connectors,
)
from app.deletion import DeletionService
from app.desktop_notifications import DesktopNotificationService
from app.documents import DocumentService
from app.errors import (
    DocumentTooLargeError,
    DushuError,
    ForbiddenError,
    UnauthorizedError,
)
from app.importers import MAX_DOCUMENT_BYTES
from app.lan import LanServer, LanSettings, LanSettingsStore, probe_lan_host
from app.memory import MemoryService
from app.memory_governance import EncryptedExportService, MemoryCorrectionService
from app.model_components import (
    ModelComponent,
    component_descriptor,
    download_component,
    find_catalog_component,
    load_catalog_components,
    register_catalog_component,
)
from app.models import Project, Space, User
from app.onboarding import SpaceConfig
from app.permissions import PermissionService
from app.restore import RestoreService
from app.review import ReviewService, SnapshotService
from app.runtime import DataDirLock, LaunchConfig
from app.storage import MetadataStore
from app.tasks import TaskService
from app.update import (
    UpdateFailedRolledBack,
    UpdateService,
    configured_update_pins,
    configured_update_public_key,
)

VERSION = "0.0.0"


class InitializeRequest(BaseModel):
    owner_email: str = Field(min_length=3, max_length=320)
    owner_password: str = Field(min_length=12, max_length=256)
    display_name: str = Field(min_length=1, max_length=80)
    storage_mode: str = "local"
    backup_dir: str | None = None
    model_dir: str | None = None
    log_dir: str | None = None
    cloud_provider: str | None = None
    cloud_model: str | None = None
    cloud_auth_method: str | None = None
    cloud_api_key: str | None = None
    cloud_login_account: str | None = None
    cloud_login_password: str | None = None


class LoginRequest(BaseModel):
    email: str
    password: str


class LogoutRequest(BaseModel):
    session_token: str


class SwitchRequest(BaseModel):
    previous_token: str | None = None
    email: str
    password: str


class LocalAccountRequest(BaseModel):
    session_token: str
    email: str
    password: str = Field(min_length=12, max_length=256)
    display_name: str = Field(min_length=1, max_length=80)


class BackupDirRequest(BaseModel):
    session_token: str
    backup_dir: str = Field(min_length=1, max_length=1024)


class PrivacySettingsRequest(BaseModel):
    session_token: str
    storage_mode: str | None = None
    cloud_route_enabled: bool | None = None
    l1_cloud_authorized: bool | None = None
    local_model_ready: bool | None = None
    cloud_provider: str | None = None
    cloud_model: str | None = None
    cloud_auth_method: str | None = None
    cloud_api_key: str | None = None
    cloud_login_account: str | None = None
    cloud_login_password: str | None = None
    clear_cloud_credentials: bool = False


class ProjectCreateRequest(BaseModel):
    session_token: str
    name: str = Field(min_length=1, max_length=200)


class DatasetCreateRequest(BaseModel):
    session_token: str
    display_name: str = Field(min_length=1, max_length=200)
    is_private: bool = True


class NoteImportRequest(BaseModel):
    session_token: str
    title: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1)
    data_class: str = "L2"


class JobActionRequest(BaseModel):
    session_token: str


class AnswerRequest(BaseModel):
    session_token: str
    project_id: str
    dataset_ids: list[str] | None = None
    dataset_id: str | None = None
    query: str = Field(min_length=1, max_length=4000)
    session_mode: str = "standard"
    context_tokens: int | None = Field(default=None, ge=100, le=6000)
    memory_session_id: str | None = None


class FeedbackRequest(BaseModel):
    session_token: str
    rating: str


class ContinuityItemRequest(BaseModel):
    session_token: str
    kind: str
    text: str = Field(min_length=1, max_length=2000)
    status: str = "current"
    dataset_id: str | None = None
    source_document_id: str | None = None
    source_chunk_id: str | None = None
    supersedes_id: str | None = None


class ContinuationActionRequest(BaseModel):
    session_token: str
    dataset_id: str | None = None


class MemoryConsentRequest(BaseModel):
    session_token: str
    consent: bool


class MemorySessionRequest(BaseModel):
    session_token: str
    project_id: str
    dataset_id: str
    mode: str = "standard"


class MemoryExchangeRequest(BaseModel):
    session_token: str
    question: str = Field(min_length=1, max_length=8000)
    answer: str = Field(min_length=1, max_length=8000)
    citation_ids: list[str] = []


class MemoryReindexRequest(BaseModel):
    session_token: str
    project_id: str


class SavePreviewRequest(BaseModel):
    session_token: str
    project_id: str
    dataset_id: str
    kind: str
    text: str = Field(min_length=1, max_length=2000)
    fact_key: str | None = None
    source_chunk_id: str | None = None


class SaveConfirmRequest(BaseModel):
    session_token: str
    supersedes_id: str | None = None


class InvitationCreateRequest(BaseModel):
    session_token: str
    email: str
    display_name: str = ""
    kind: str = "member_invite"
    role_template: str | None = None
    dataset_id: str | None = None
    ttl_hours: int = 24


class InvitationAcceptRequest(BaseModel):
    code: str
    password: str | None = None
    display_name: str | None = None
    device_name: str | None = None


class GrantRequest(BaseModel):
    session_token: str
    target_user_id: str
    role_template: str | None = None
    permissions: list[str] | None = None


class LanSettingsRequest(BaseModel):
    session_token: str
    enabled: bool | None = None
    bind_host: str | None = None
    port: int | None = None


class LanProbeRequest(BaseModel):
    session_token: str
    base_url: str
    timeout: float = 1.5


class TaskDraftCreateRequest(BaseModel):
    session_token: str
    project_id: str
    text: str = Field(min_length=1, max_length=8000)
    idempotency_key: str = Field(min_length=1, max_length=120)


class TaskConfirmRequest(BaseModel):
    session_token: str
    idempotency_key: str = Field(min_length=1, max_length=120)
    explicit_authorized: bool = False


class TaskActionRequest(BaseModel):
    session_token: str
    action: str
    idempotency_key: str = Field(min_length=1, max_length=120)
    expected_version: int | None = None
    note: str | None = None
    checklist: list[dict] | None = None
    result_summary: str | None = None


class TaskCommandRequest(BaseModel):
    session_token: str
    task_id: str
    command: str
    idempotency_key: str = Field(min_length=1, max_length=120)
    result_summary: str | None = None
    note: str | None = None


class TaskMessageRequest(BaseModel):
    session_token: str
    content: str = Field(min_length=1, max_length=8000)
    idempotency_key: str = Field(min_length=1, max_length=120)
    kind: str = "message"
    attachments: list[str] = []


class TaskAiClaimRequest(BaseModel):
    session_token: str
    ai_user_id: str
    idempotency_key: str | None = None


class TaskAiActionRequest(BaseModel):
    session_token: str
    ai_user_id: str
    action: str
    idempotency_key: str = Field(min_length=1, max_length=120)
    note: str | None = None
    checklist: list[dict] | None = None
    result_summary: str | None = None


class TaskSnapshotRequest(BaseModel):
    session_token: str
    reference_document_ids: list[str] = []
    retention_policy: str = "delete_payload_on_close"


class TaskFindingRequest(BaseModel):
    session_token: str
    location: str = Field(min_length=1, max_length=300)
    excerpt: str = Field(min_length=1, max_length=4000)
    category: str = Field(min_length=1, max_length=60)
    severity: str
    explanation: str = Field(min_length=1, max_length=4000)
    suggestion: str | None = None
    evidence_ids: list[str] = []
    verification_status: str = "unverified"


class TaskFindingDecisionRequest(BaseModel):
    session_token: str
    decision: str
    note: str | None = None


class MemoryCorrectRequest(BaseModel):
    session_token: str
    new_text: str = Field(min_length=1, max_length=200000)
    reason: str | None = Field(default=None, max_length=4000)


class MemoryExportRequest(BaseModel):
    session_token: str
    project_id: str
    passphrase: str = Field(min_length=8, max_length=512)


class MemoryExportVerifyRequest(BaseModel):
    session_token: str
    passphrase: str = Field(min_length=8, max_length=512)


class BackupCreateRequest(BaseModel):
    session_token: str
    kind: str = "manual"


class BackupRestoreRequest(BaseModel):
    session_token: str
    target_dir: str = Field(min_length=1, max_length=1024)


class BackupScheduleUpdateRequest(BaseModel):
    session_token: str
    enabled: bool | None = None
    paused: bool | None = None
    daily_time_utc: str | None = None
    weekly_day: int | None = None


class ConnectorPolicyUpdateRequest(BaseModel):
    session_token: str
    local_directory_allowlist: list[str] = []


class ConnectorAuthorizeRequest(BaseModel):
    session_token: str
    source_type: str = Field(min_length=1, max_length=40)
    source_uri: str | None = None


class ModelComponentRegisterRequest(BaseModel):
    session_token: str
    component_id: str = Field(min_length=1, max_length=80)
    display_name: str = Field(min_length=1, max_length=120)
    role: str = Field(default="model", max_length=40)
    filename: str = Field(min_length=1, max_length=200)
    size_bytes: int = Field(gt=0)
    sha256: str = Field(min_length=64, max_length=64)
    source_url: str = Field(min_length=1, max_length=1024)


class UpdateVerifyRequest(BaseModel):
    session_token: str
    bundle_dir: str = Field(min_length=1, max_length=1024)


class UpdateApplyRequest(BaseModel):
    session_token: str
    bundle_dir: str = Field(min_length=1, max_length=1024)
    active_app_dir: str = Field(min_length=1, max_length=1024)


class TaskAdoptRequest(BaseModel):
    session_token: str
    base_hash: str = Field(min_length=1, max_length=64)
    new_text: str = Field(min_length=1, max_length=200000)
    note: str | None = None


def _bearer_token(authorization: str | None) -> str:
    if not authorization:
        return ""
    scheme, _, credentials = authorization.partition(" ")
    if scheme.lower() != "bearer":
        return ""
    return credentials.strip()


def create_app(config: LaunchConfig) -> FastAPI:
    lock = DataDirLock(config.data_dir)
    started_at = time.monotonic()
    state: dict[str, object] = {"lock_failed": None}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        store: MetadataStore | None = None
        lan_server: LanServer | None = None
        backup_scheduler: asyncio.Task[None] | None = None
        try:
            lock.acquire()
        except Exception as exc:  # surfaced through /health, never swallowed
            state["lock_failed"] = str(exc)
            raise
        try:
            store = MetadataStore(data_dir=config.data_dir)
            app.state.metadata_store = store
            DocumentService(store).recover_interrupted_jobs()
            MemoryService(store).recover_learning_jobs()
            TaskService(store).recover()

            async def _backup_scheduler_loop() -> None:
                while True:
                    await asyncio.sleep(60)
                    try:
                        space_config = onboarding.load_space_config(store.data_dir)
                        if space_config is not None:
                            await asyncio.to_thread(
                                BackupService(store).run_scheduled_backup,
                                space_config.owner_id,
                            )
                    except Exception as exc:
                        # Failures are persisted by BackupService and surfaced in schedule status.
                        logging.getLogger("dushu.backup").warning(
                            "backup_scheduler_tick_failed category=%s", type(exc).__name__
                        )

            backup_scheduler = asyncio.create_task(_backup_scheduler_loop())
            lan_settings = LanSettingsStore(store.data_dir).load()
            if lan_settings.enabled:
                lan_server = LanServer(lan_settings, store)
                lan_server.start()
                app.state.lan_server = lan_server
            yield
        finally:
            if backup_scheduler is not None:
                backup_scheduler.cancel()
                with suppress(asyncio.CancelledError):
                    await backup_scheduler
            if lan_server is not None:
                lan_server.stop()
                app.state.lan_server = None
            if store is not None:
                store.close()
            lock.release()

    app = FastAPI(
        title="Dushu core service",
        version=VERSION,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    # The loopback API still requires the per-launch bearer token. CORS only lets the
    # bundled Tauri webview (and the local Vite dev server) send that token; a random
    # website cannot read responses or pass a preflight for the custom headers.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://tauri.localhost",
            "https://tauri.localhost",
            "tauri://localhost",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Dushu-Session"],
    )

    @app.exception_handler(DushuError)
    async def _dushu_error(_: Request, exc: DushuError) -> JSONResponse:
        status_map = {
            "validation_error": 422,
            "unauthorized": 401,
            "invalid_credentials": 401,
            "session_invalid": 401,
            "forbidden": 403,
            "consent_required": 403,
            "cloud_route_denied": 403,
            "not_found": 404,
            "conflict": 409,
            "stale_base_hash": 409,
            "job_terminal": 409,
            "invitation_expired": 409,
            "invitation_used": 409,
            "invitation_revoked": 409,
            "draft_ambiguous": 409,
            "task_terminal": 409,
            "task_state_conflict": 409,
            "review_closure_required": 409,
            "stale_task_version": 409,
            "duplicate_task_event": 409,
            "task_authorization_required": 403,
            "lan_disabled": 403,
            "connector_restricted": 403,
            "backup_maintenance": 409,
            "update_verification_failed": 409,
            "update_rehearsal_failed": 409,
            "update_failed_rolled_back": 409,
            "host_offline": 503,
            "unsupported_format": 422,
            "secret_detected": 422,
            "document_too_large": 413,
            "source_integrity_failed": 500,
            "insufficient_disk": 507,
            "self_test_failed": 500,
            "model_unavailable": 503,
            "model_download_failed": 502,
            "download_cancelled": 409,
            "decryption_failed": 500,
            "key_protection_error": 500,
            "encryption_not_configured": 500,
            "dushu_error": 500,
        }
        status_code = status_map.get(exc.code, 500)
        return JSONResponse(
            status_code=status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    app.state.config = config
    app.state.lock = lock
    app.state.started_at = started_at
    app.state.lock_failure = state

    async def require_launch_token(
        request: Request,
        authorization: Annotated[str | None, Header()] = None,
    ) -> None:
        expected = request.app.state.config.token
        supplied = _bearer_token(authorization)
        if not supplied or not secrets.compare_digest(supplied, expected):
            # Deliberately terse: no hint about whether a token was present or expected.
            raise HTTPException(status_code=401, detail="unauthorized")

    @app.get("/health", dependencies=[Depends(require_launch_token)])
    async def health(request: Request) -> JSONResponse:
        held = request.app.state.lock.held
        uptime = round(time.monotonic() - request.app.state.started_at, 3)
        if not held:
            payload = {
                "status": "degraded",
                "version": VERSION,
                "uptime_s": uptime,
                "checks": {
                    "data_dir_lock": "not-held",
                    "metadata_store": "unavailable",
                },
            }
            return JSONResponse(status_code=503, content=payload)

        data_dir = request.app.state.config.data_dir
        writable = _probe_writable(data_dir)
        store = getattr(request.app.state, "metadata_store", None)
        store_ready = bool(store is not None and store.check_health())
        healthy = writable and store_ready
        payload = {
            "status": "ok" if healthy else "degraded",
            "version": VERSION,
            "uptime_s": uptime,
            "checks": {
                "data_dir_lock": "held",
                "data_dir_writable": "yes" if writable else "no",
                "metadata_store": "ready" if store_ready else "unavailable",
            },
        }
        return JSONResponse(status_code=200 if healthy else 503, content=payload)

    @app.get("/version", dependencies=[Depends(require_launch_token)])
    async def version() -> dict[str, object]:
        import sys

        return {
            "version": VERSION,
            "python": ".".join(str(part) for part in sys.version_info[:3]),
        }

    def _store(request: Request) -> MetadataStore:
        store = getattr(request.app.state, "metadata_store", None)
        if store is None:
            raise HTTPException(status_code=503, detail="service_not_ready")
        return store

    def _session(request: Request, token: str) -> tuple[object, auth.SessionContext, SpaceConfig]:
        store = _store(request)
        context = auth.resolve_session(store, token)
        config = onboarding.ensure_config(store)
        return store, context, config

    def _owner(
        request: Request, token: str
    ) -> tuple[MetadataStore, auth.SessionContext, SpaceConfig]:
        store, context, config = _session(request, token)
        if not (context.user.is_owner and context.user.kind == "human"):
            raise ForbiddenError("只有空间所有者可以修改隐私设置或创建本机账号")
        return store, context, config

    @app.get("/onboarding/status", dependencies=[Depends(require_launch_token)])
    async def onboarding_status(request: Request) -> dict[str, object]:
        store = _store(request)
        config = onboarding.load_space_config(store.data_dir)
        if config is None:
            return {"initialized": False}
        return {
            "initialized": True,
            "owner_display_name": config.owner_display_name,
            "storage_mode": config.storage_mode,
            "cloud_route_enabled": config.cloud_route_enabled,
            "l1_cloud_authorized": config.l1_cloud_authorized,
            "local_model_ready": config.local_model_ready,
            "directories": onboarding.space_directories(config),
            "compatibility": onboarding.run_compatibility_checks(store.data_dir),
            "model_self_test": onboarding.run_model_self_test(config),
        }

    @app.post("/onboarding/initialize", dependencies=[Depends(require_launch_token)])
    async def onboarding_initialize(body: InitializeRequest, request: Request) -> dict[str, object]:
        store = _store(request)
        result = onboarding.initialize_space(
            store,
            owner_email=body.owner_email,
            owner_password=body.owner_password,
            display_name=body.display_name,
            storage_mode=body.storage_mode,
            backup_dir=body.backup_dir,
            model_dir=body.model_dir,
            log_dir=body.log_dir,
            cloud_provider=body.cloud_provider or onboarding.DEFAULT_CLOUD_PROVIDER,
            cloud_model=body.cloud_model or onboarding.DEFAULT_CLOUD_MODEL,
            cloud_auth_method=body.cloud_auth_method or onboarding.DEFAULT_CLOUD_AUTH_METHOD,
            cloud_api_key=body.cloud_api_key,
            cloud_login_account=body.cloud_login_account,
            cloud_login_password=body.cloud_login_password,
        )
        config: SpaceConfig = result["config"]
        return {
            "initialized": True,
            "owner_id": result["owner"].id,
            "owner_display_name": config.owner_display_name,
            "storage_mode": config.storage_mode,
            "cloud_route_enabled": config.cloud_route_enabled,
            "cloud_provider": config.cloud_provider,
            "cloud_model": config.cloud_model,
            "cloud_auth_method": config.cloud_auth_method,
            "local_model_ready": config.local_model_ready,
            "directories": onboarding.space_directories(config),
            "storage_self_test": result["storage_self_test"],
            "model_self_test": result["model_self_test"],
            "compatibility": result["compatibility"],
        }

    @app.post("/account/login", dependencies=[Depends(require_launch_token)])
    async def account_login(body: LoginRequest, request: Request) -> dict[str, object]:
        store = _store(request)
        onboarding.ensure_config(store)
        token = auth.authenticate(store, email=body.email, password=body.password)
        context = auth.resolve_session(store, token.token)
        return {
            "session_token": token.token,
            "expires_at": token.expires_at.isoformat(),
            "user": {
                "id": context.user.id,
                "email": context.user.email,
                "display_name": context.user.display_name,
                "kind": context.user.kind,
                "is_owner": bool(context.user.is_owner),
            },
        }

    @app.post("/account/logout", dependencies=[Depends(require_launch_token)])
    async def account_logout(body: LogoutRequest, request: Request) -> dict[str, object]:
        store = _store(request)
        return {"revoked": onboarding.logout(store, body.session_token)}

    @app.post("/account/switch", dependencies=[Depends(require_launch_token)])
    async def account_switch(body: SwitchRequest, request: Request) -> dict[str, object]:
        store = _store(request)
        onboarding.ensure_config(store)
        token = onboarding.switch_account(
            store,
            previous_token=body.previous_token,
            email=body.email,
            password=body.password,
        )
        context = auth.resolve_session(store, token.token)
        return {
            "session_token": token.token,
            "expires_at": token.expires_at.isoformat(),
            "user": {
                "id": context.user.id,
                "email": context.user.email,
                "display_name": context.user.display_name,
                "kind": context.user.kind,
                "is_owner": bool(context.user.is_owner),
            },
        }

    @app.post("/account/members", dependencies=[Depends(require_launch_token)])
    async def account_create_local(
        body: LocalAccountRequest, request: Request
    ) -> dict[str, object]:
        store, context, _ = _owner(request, body.session_token)
        user = onboarding.create_local_account(
            store,
            actor_user_id=context.user.id,
            email=body.email,
            password=body.password,
            display_name=body.display_name,
        )
        workspace = InvitationService(store).ensure_personal_workspace(context.user.id, user.id)
        return {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "kind": user.kind,
            "workspace": workspace,
        }

    @app.get("/privacy/summary", dependencies=[Depends(require_launch_token)])
    async def privacy_summary(
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        if not x_dushu_session:
            raise UnauthorizedError("需要先登录本机账号")
        store, _context, config = _session(request, x_dushu_session)
        return onboarding.privacy_summary(store, config)

    @app.patch("/privacy/settings", dependencies=[Depends(require_launch_token)])
    async def privacy_settings(body: PrivacySettingsRequest, request: Request) -> dict[str, object]:
        store, _context, config = _owner(request, body.session_token)
        updated = onboarding.update_privacy_settings(
            store,
            config,
            storage_mode=body.storage_mode,
            cloud_route_enabled=body.cloud_route_enabled,
            l1_cloud_authorized=body.l1_cloud_authorized,
            local_model_ready=body.local_model_ready,
            cloud_provider=body.cloud_provider,
            cloud_model=body.cloud_model,
            cloud_auth_method=body.cloud_auth_method,
            cloud_api_key=body.cloud_api_key,
            cloud_login_account=body.cloud_login_account,
            cloud_login_password=body.cloud_login_password,
            clear_cloud_credentials=body.clear_cloud_credentials,
        )
        return onboarding.privacy_summary(store, updated)

    @app.patch("/storage/backup-dir", dependencies=[Depends(require_launch_token)])
    async def storage_backup_dir(body: BackupDirRequest, request: Request) -> dict[str, object]:
        store, _context, config = _owner(request, body.session_token)
        updated = onboarding.update_backup_directory(store, config, body.backup_dir)
        return onboarding.privacy_summary(store, updated)

    def _header_user(request: Request, header_token: str | None) -> tuple[MetadataStore, User]:
        if not header_token:
            raise UnauthorizedError("需要先登录本机账号")
        store, context, _ = _session(request, header_token)
        return store, context.user

    def _submission_payload(submission: object) -> dict[str, object]:
        return {
            "document": submission.document,  # type: ignore[attr-defined]
            "version": submission.version,  # type: ignore[attr-defined]
            "job": submission.job,  # type: ignore[attr-defined]
            "duplicate": submission.duplicate,  # type: ignore[attr-defined]
        }

    @app.get("/projects", dependencies=[Depends(require_launch_token)])
    async def list_projects(
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        with store.session() as db:
            spaces = list(db.scalars(select(Space).where(Space.owner_user_id == user.id)))
            space_ids = [space.id for space in spaces]
            projects = (
                list(
                    db.scalars(
                        select(Project)
                        .where(Project.space_id.in_(space_ids))
                        .order_by(Project.created_at.asc())
                    )
                )
                if space_ids
                else []
            )
            rows = [
                {"id": project.id, "name": project.name, "shared": False, "datasets": []}
                for project in projects
            ]
        datasets = [
            dataset
            for dataset in PermissionService(store).list_authorized_datasets(user.id)
            if not dataset.is_ephemeral
        ]
        by_project = {row["id"]: row for row in rows}
        missing_project_ids = sorted(
            {dataset.project_id for dataset in datasets if dataset.project_id not in by_project}
        )
        if missing_project_ids:
            with store.session() as db:
                for project in db.scalars(
                    select(Project).where(Project.id.in_(missing_project_ids))
                ):
                    row = {
                        "id": project.id,
                        "name": project.name,
                        "shared": True,
                        "datasets": [],
                    }
                    rows.append(row)
                    by_project[project.id] = row
        for dataset in datasets:
            row = by_project.get(dataset.project_id)
            if row is not None:
                row["datasets"].append(
                    {
                        "id": dataset.id,
                        "display_name": dataset.display_name,
                        "is_private": dataset.is_private,
                        "is_inbox": dataset.is_inbox,
                        "data_class": "L2",
                    }
                )
        return {"projects": rows}

    @app.post("/projects", dependencies=[Depends(require_launch_token)])
    async def create_project(body: ProjectCreateRequest, request: Request) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        project = PermissionService(store).create_project(user.id, body.name)
        return {"id": project.id, "name": project.name}

    @app.post("/projects/{project_id}/datasets", dependencies=[Depends(require_launch_token)])
    async def create_dataset(
        project_id: str, body: DatasetCreateRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        dataset = PermissionService(store).create_dataset(
            user.id,
            project_id=project_id,
            display_name=body.display_name,
            is_private=body.is_private,
        )
        return {
            "id": dataset.id,
            "project_id": dataset.project_id,
            "display_name": dataset.display_name,
            "is_private": dataset.is_private,
        }

    @app.post(
        "/datasets/{dataset_id}/documents/import", dependencies=[Depends(require_launch_token)]
    )
    async def import_document(
        dataset_id: str,
        request: Request,
        background_tasks: BackgroundTasks,
        session_token: Annotated[str, Form()],
        file: UploadFile = File(...),  # noqa: B008 - FastAPI multipart declaration
        data_class: str = Form("L2"),
        title: str | None = Form(None),
    ) -> dict[str, object]:
        store, user = _header_user(request, session_token)
        data = await file.read(MAX_DOCUMENT_BYTES + 1)
        if len(data) > MAX_DOCUMENT_BYTES:
            raise DocumentTooLargeError("document exceeds the 20 MB import limit")
        service = DocumentService(store)
        submission = service.import_document(
            user.id,
            dataset_id,
            filename=file.filename or "document",
            media_type=file.content_type,
            data=data,
            title=title,
            data_class=data_class,
        )
        if not submission.duplicate and submission.job["stage"] == "queued":
            background_tasks.add_task(service.process_job, submission.job["id"])
        return _submission_payload(submission)

    @app.post("/datasets/{dataset_id}/notes", dependencies=[Depends(require_launch_token)])
    async def import_note(
        dataset_id: str,
        body: NoteImportRequest,
        request: Request,
        background_tasks: BackgroundTasks,
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        service = DocumentService(store)
        submission = service.import_document(
            user.id,
            dataset_id,
            filename=f"{body.title}.txt",
            media_type="text/note",
            text=body.text,
            title=body.title,
            data_class=body.data_class,
        )
        if not submission.duplicate and submission.job["stage"] == "queued":
            background_tasks.add_task(service.process_job, submission.job["id"])
        return _submission_payload(submission)

    @app.post("/documents/{document_id}/versions", dependencies=[Depends(require_launch_token)])
    async def update_document_version(
        document_id: str,
        request: Request,
        background_tasks: BackgroundTasks,
        session_token: Annotated[str, Form()],
        base_hash: Annotated[str, Form()],
        file: UploadFile = File(...),  # noqa: B008 - FastAPI multipart declaration
        data_class: str | None = Form(None),
        title: str | None = Form(None),
    ) -> dict[str, object]:
        store, user = _header_user(request, session_token)
        data = await file.read(MAX_DOCUMENT_BYTES + 1)
        if len(data) > MAX_DOCUMENT_BYTES:
            raise DocumentTooLargeError("document exceeds the 20 MB import limit")
        service = DocumentService(store)
        submission = service.update_document(
            user.id,
            document_id,
            base_hash=base_hash,
            filename=file.filename or "document",
            media_type=file.content_type,
            data=data,
            title=title,
            data_class=data_class,
        )
        if not submission.duplicate and submission.job["stage"] == "queued":
            background_tasks.add_task(service.process_job, submission.job["id"])
        return _submission_payload(submission)

    @app.get("/datasets/{dataset_id}/documents", dependencies=[Depends(require_launch_token)])
    async def list_documents(
        dataset_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"documents": DocumentService(store).list_documents(user.id, dataset_id)}

    @app.get("/documents/{document_id}", dependencies=[Depends(require_launch_token)])
    async def get_document(
        document_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return DocumentService(store).get_document(user.id, document_id)

    @app.get(
        "/documents/{document_id}/versions/{version_number}/original",
        dependencies=[Depends(require_launch_token)],
    )
    async def get_original(
        document_id: str,
        version_number: int,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> Response:
        store, user = _header_user(request, x_dushu_session)
        data, version = DocumentService(store).read_original(user.id, document_id, version_number)
        return Response(content=data, media_type=version["media_type"])

    @app.get("/datasets/{dataset_id}/jobs", dependencies=[Depends(require_launch_token)])
    async def list_jobs(
        dataset_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"jobs": DocumentService(store).list_jobs(user.id, dataset_id)}

    @app.get("/jobs/{job_id}", dependencies=[Depends(require_launch_token)])
    async def get_job(
        job_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return DocumentService(store).get_job(user.id, job_id)

    @app.post("/jobs/{job_id}/retry", dependencies=[Depends(require_launch_token)])
    async def retry_job(
        job_id: str,
        body: JobActionRequest,
        request: Request,
        background_tasks: BackgroundTasks,
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        service = DocumentService(store)
        job = service.retry_job(user.id, job_id)
        if job["stage"] == "queued":
            background_tasks.add_task(service.process_job, job_id)
        return job

    @app.post("/jobs/{job_id}/cancel", dependencies=[Depends(require_launch_token)])
    async def cancel_job(
        job_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return DocumentService(store).cancel_job(user.id, job_id)

    @app.get("/chunks/{chunk_id}", dependencies=[Depends(require_launch_token)])
    async def resolve_chunk(
        chunk_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return DocumentService(store).resolve_chunk(user.id, chunk_id)

    @app.get("/chunks/{chunk_id}/source", dependencies=[Depends(require_launch_token)])
    async def read_chunk_text(
        chunk_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"text": DocumentService(store).read_chunk_source(user.id, chunk_id)}

    @app.post("/chat/answer", dependencies=[Depends(require_launch_token)])
    async def chat_answer(body: AnswerRequest, request: Request) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        dataset_ids = body.dataset_ids or ([body.dataset_id] if body.dataset_id else [])
        answer = AnswerService(store).answer(
            user.id,
            project_id=body.project_id,
            dataset_ids=dataset_ids,
            query=body.query,
            session_mode=body.session_mode,
            context_tokens=body.context_tokens,
        )
        if body.memory_session_id:
            citation_ids = [str(item.get("chunk_id")) for item in answer.get("citations", [])]
            answer["memory_exchange"] = MemoryService(store).record_exchange(
                user.id,
                body.memory_session_id,
                question=body.query,
                answer=str(answer.get("text", "")),
                citation_ids=citation_ids,
            )
        return answer

    @app.post("/answers/{answer_id}/feedback", dependencies=[Depends(require_launch_token)])
    async def answer_feedback(
        answer_id: str, body: FeedbackRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return AnswerService(store).submit_feedback(user.id, answer_id, body.rating)

    @app.get("/projects/{project_id}/continuation", dependencies=[Depends(require_launch_token)])
    async def get_continuation(
        project_id: str,
        request: Request,
        dataset_id: str | None = None,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return ContinuityService(store).get_continuity(user.id, project_id, dataset_id)

    @app.post(
        "/projects/{project_id}/continuation/items",
        dependencies=[Depends(require_launch_token)],
    )
    async def record_continuity_item(
        project_id: str, body: ContinuityItemRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return ContinuityService(store).record_item(
            user.id,
            project_id,
            kind=body.kind,
            text=body.text,
            status=body.status,
            dataset_id=body.dataset_id,
            source_document_id=body.source_document_id,
            source_chunk_id=body.source_chunk_id,
            supersedes_id=body.supersedes_id,
        )

    @app.post("/projects/{project_id}/continue", dependencies=[Depends(require_launch_token)])
    async def continue_project_work(
        project_id: str, body: ContinuationActionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return ContinuityService(store).continue_work(user.id, project_id, body.dataset_id)

    @app.get("/memory/settings", dependencies=[Depends(require_launch_token)])
    async def memory_settings(
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return MemoryService(store).get_consent(user.id)

    @app.post("/memory/settings/consent", dependencies=[Depends(require_launch_token)])
    async def memory_consent(body: MemoryConsentRequest, request: Request) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return MemoryService(store).set_learning_consent(user.id, body.consent)

    @app.get("/memory/overview", dependencies=[Depends(require_launch_token)])
    async def memory_overview(
        request: Request,
        project_id: str | None = None,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return MemoryService(store).overview(user.id, project_id=project_id)

    @app.post("/memory/sessions", dependencies=[Depends(require_launch_token)])
    async def create_memory_session(
        body: MemorySessionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return MemoryService(store).create_session(
            user.id,
            project_id=body.project_id,
            dataset_id=body.dataset_id,
            mode=body.mode,
        )

    @app.get("/memory/sessions", dependencies=[Depends(require_launch_token)])
    async def list_memory_sessions(
        request: Request,
        project_id: str | None = None,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"sessions": MemoryService(store).list_sessions(user.id, project_id=project_id)}

    @app.get("/memory/sessions/{session_id}", dependencies=[Depends(require_launch_token)])
    async def get_memory_session(
        session_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return MemoryService(store).get_session_detail(user.id, session_id)

    @app.post(
        "/memory/sessions/{session_id}/messages", dependencies=[Depends(require_launch_token)]
    )
    async def record_memory_exchange(
        session_id: str, body: MemoryExchangeRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return MemoryService(store).record_exchange(
            user.id,
            session_id,
            question=body.question,
            answer=body.answer,
            citation_ids=body.citation_ids,
        )

    @app.post("/memory/sessions/{session_id}/end", dependencies=[Depends(require_launch_token)])
    async def end_memory_session(
        session_id: str,
        body: JobActionRequest,
        request: Request,
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return MemoryService(store).end_session(user.id, session_id)

    @app.post("/memory/cleanup", dependencies=[Depends(require_launch_token)])
    async def cleanup_memory(body: JobActionRequest, request: Request) -> dict[str, object]:
        _store(request)
        auth.resolve_session(_store(request), body.session_token)
        return MemoryService(_store(request)).cleanup_expired()

    @app.get("/memory/entries", dependencies=[Depends(require_launch_token)])
    async def list_memory_entries(
        request: Request,
        project_id: str | None = None,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"entries": MemoryService(store).list_entries(user.id, project_id=project_id)}

    @app.get("/memory/conflicts", dependencies=[Depends(require_launch_token)])
    async def list_memory_conflicts(
        request: Request,
        project_id: str | None = None,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"conflicts": MemoryService(store).list_conflicts(user.id, project_id=project_id)}

    @app.post("/memory/save-preview", dependencies=[Depends(require_launch_token)])
    async def memory_save_preview(body: SavePreviewRequest, request: Request) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return MemoryService(store).preview_save(
            user.id,
            project_id=body.project_id,
            dataset_id=body.dataset_id,
            kind=body.kind,
            text=body.text,
            fact_key=body.fact_key,
            source_chunk_id=body.source_chunk_id,
        )

    @app.post("/memory/previews/{preview_id}/confirm", dependencies=[Depends(require_launch_token)])
    async def memory_confirm_preview(
        preview_id: str, body: SaveConfirmRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return MemoryService(store).confirm_save(
            user.id, preview_id, supersedes_id=body.supersedes_id
        )

    @app.post("/memory/previews/{preview_id}/cancel", dependencies=[Depends(require_launch_token)])
    async def memory_cancel_preview(
        preview_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return MemoryService(store).cancel_save(user.id, preview_id)

    @app.post("/memory/reindex", dependencies=[Depends(require_launch_token)])
    async def memory_reindex(body: MemoryReindexRequest, request: Request) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return MemoryService(store).reindex_memory(user.id, body.project_id)

    @app.post("/memory/learning/recover", dependencies=[Depends(require_launch_token)])
    async def recover_learning(body: JobActionRequest, request: Request) -> dict[str, object]:
        _store(request)
        auth.resolve_session(_store(request), body.session_token)
        recovered = MemoryService(_store(request)).recover_learning_jobs()
        return {"recovered": recovered}

    @app.post("/memory/learning/process", dependencies=[Depends(require_launch_token)])
    async def process_learning(body: JobActionRequest, request: Request) -> dict[str, object]:
        store = _store(request)
        context = auth.resolve_session(store, body.session_token)
        jobs = MemoryService(store).process_learning_jobs(context.user.id)
        return {"jobs": jobs}

    @app.get("/memory/feedback", dependencies=[Depends(require_launch_token)])
    async def memory_feedback(
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"feedback": MemoryService(store).feedback_states(user.id)}

    # --- Step 08: collaboration, invitations, member administration, LAN adapter ---

    @app.post("/invitations", dependencies=[Depends(require_launch_token)])
    async def create_invitation(
        body: InvitationCreateRequest, request: Request
    ) -> dict[str, object]:
        store, context, _ = _owner(request, body.session_token)
        return InvitationService(store).create_invitation(
            context.user.id,
            email=body.email,
            display_name=body.display_name,
            kind=body.kind,
            role_template=body.role_template,
            dataset_id=body.dataset_id,
            ttl_hours=body.ttl_hours,
        )

    @app.get("/invitations", dependencies=[Depends(require_launch_token)])
    async def list_invitations(
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, context, _ = _owner(request, x_dushu_session or "")
        return {"invitations": InvitationService(store).list_invitations(context.user.id)}

    @app.post("/invitations/accept", dependencies=[Depends(require_launch_token)])
    async def accept_invitation(
        body: InvitationAcceptRequest, request: Request
    ) -> dict[str, object]:
        store = _store(request)
        onboarding.ensure_config(store)
        return InvitationService(store).accept_invitation(
            body.code,
            password=body.password,
            display_name=body.display_name,
            device_name=body.device_name,
        )

    @app.post("/invitations/{invitation_id}/revoke", dependencies=[Depends(require_launch_token)])
    async def revoke_invitation(
        invitation_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, context, _ = _owner(request, body.session_token)
        return InvitationService(store).revoke_invitation(context.user.id, invitation_id)

    @app.get("/members", dependencies=[Depends(require_launch_token)])
    async def list_members(
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, context, _ = _owner(request, x_dushu_session or "")
        service = MemberService(store)
        return {
            "members": service.list_members(context.user.id),
            "role_templates": service.role_templates(),
            "permission_types": ["read", "write", "delete", "share"],
        }

    @app.post("/members/{member_id}/disable", dependencies=[Depends(require_launch_token)])
    async def disable_member(
        member_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, context, _ = _owner(request, body.session_token)
        return MemberService(store).disable_member(context.user.id, member_id)

    @app.post("/members/{member_id}/workspace", dependencies=[Depends(require_launch_token)])
    async def provision_member_workspace(
        member_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, context, _ = _owner(request, body.session_token)
        return MemberService(store).ensure_workspace(context.user.id, member_id)

    @app.get("/permissions/roles", dependencies=[Depends(require_launch_token)])
    async def permission_roles(
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        _header_user(request, x_dushu_session)
        return {"role_templates": MemberService.role_templates()}

    @app.get("/datasets/{dataset_id}/grants", dependencies=[Depends(require_launch_token)])
    async def list_grants(
        dataset_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"grants": MemberService(store).list_grants(user.id, dataset_id)}

    @app.post("/datasets/{dataset_id}/grants", dependencies=[Depends(require_launch_token)])
    async def grant_dataset(
        dataset_id: str, body: GrantRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        permissions = PermissionService(store)
        permissions.grant(
            user.id,
            dataset_id,
            body.target_user_id,
            role_template=body.role_template,
            permissions=body.permissions,
        )
        grants = MemberService(store).list_grants(user.id, dataset_id)
        grant = next((row for row in grants if row["user_id"] == body.target_user_id), None)
        return {"grant": grant}

    @app.post(
        "/datasets/{dataset_id}/grants/{user_id}/revoke",
        dependencies=[Depends(require_launch_token)],
    )
    async def revoke_dataset_grant(
        dataset_id: str, user_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, context, _ = _session(request, body.session_token)
        return PermissionService(store).revoke_with_receipt(context.user.id, dataset_id, user_id)

    @app.get("/devices", dependencies=[Depends(require_launch_token)])
    async def list_devices(
        request: Request,
        member_id: str | None = None,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, context, _ = _owner(request, x_dushu_session or "")
        return {"devices": DeviceService(store).list_devices(context.user.id, member_id=member_id)}

    @app.post("/devices/{device_id}/revoke", dependencies=[Depends(require_launch_token)])
    async def revoke_device(
        device_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, context, _ = _owner(request, body.session_token)
        return DeviceService(store).revoke_device(context.user.id, device_id)

    def _lan_status(store: MetadataStore, request: Request) -> dict[str, object]:
        settings = LanSettingsStore(store.data_dir).load()
        server = getattr(request.app.state, "lan_server", None)
        payload = settings.public_dict()
        payload["server_running"] = bool(server is not None and server.running)
        if payload["server_running"] and server is not None:
            payload["base_url"] = server.base_url
            payload["presence"] = probe_lan_host(server.base_url)
        elif settings.enabled:
            payload["presence"] = {
                "available": False,
                "state": "adapter_not_running",
                "host_online": False,
                "message": "局域网适配已启用但服务未运行\uff0c需要重启核心服务",
            }
        else:
            payload["presence"] = {
                "available": False,
                "state": "disabled",
                "host_online": False,
                "message": "局域网协作默认关闭\uff0c仅所有者可显式开启",
            }
        return payload

    @app.get("/lan/settings", dependencies=[Depends(require_launch_token)])
    async def get_lan_settings(
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, context, _ = _owner(request, x_dushu_session or "")
        del context
        return _lan_status(store, request)

    @app.patch("/lan/settings", dependencies=[Depends(require_launch_token)])
    async def update_lan_settings(body: LanSettingsRequest, request: Request) -> dict[str, object]:
        store, context, _ = _owner(request, body.session_token)
        store_settings = LanSettingsStore(store.data_dir)
        current = store_settings.load()
        desired = LanSettings(
            enabled=current.enabled if body.enabled is None else body.enabled,
            bind_host=current.bind_host if body.bind_host is None else body.bind_host,
            port=current.port if body.port is None else body.port,
        )
        existing: LanServer | None = getattr(request.app.state, "lan_server", None)
        if existing is not None and existing.running:
            existing.stop()
            request.app.state.lan_server = None
        started: LanServer | None = None
        if desired.enabled:
            try:
                started = LanServer(desired, store).start()
            except OSError as exc:
                # Do not persist an enabled state we could not actually start.
                if existing is not None and current.enabled:
                    try:
                        request.app.state.lan_server = LanServer(current, store).start()
                    except OSError:
                        request.app.state.lan_server = None
                raise HTTPException(status_code=409, detail="lan_bind_failed") from exc
        saved = store_settings.save(desired)
        request.app.state.lan_server = started
        from app.storage import record_audit

        with store.session() as db:
            record_audit(
                db,
                actor_user_id=context.user.id,
                action="lan.settings",
                target_type="space",
                target_id="lan",
                detail={
                    "status": "enabled" if saved.enabled else "disabled",
                    "host_online": bool(started is not None and started.running),
                },
            )
        return _lan_status(store, request)

    @app.post("/lan/probe", dependencies=[Depends(require_launch_token)])
    async def probe_lan(body: LanProbeRequest, request: Request) -> dict[str, object]:
        _session(request, body.session_token)
        base_url = body.base_url.strip()
        if not base_url.startswith("https://"):
            raise HTTPException(status_code=422, detail="lan_base_url_must_be_https")
        timeout = max(0.2, min(float(body.timeout), 5.0))
        return {"base_url": base_url, **probe_lan_host(base_url, timeout=timeout)}

    # --- Step 09: durable delegation, tasks, messages, notifications, AI queue ---

    @app.post("/tasks/drafts", dependencies=[Depends(require_launch_token)])
    async def create_task_draft(
        body: TaskDraftCreateRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return TaskService(store).create_draft(
            user.id,
            project_id=body.project_id,
            text=body.text,
            idempotency_key=body.idempotency_key,
        )

    @app.get("/tasks/drafts", dependencies=[Depends(require_launch_token)])
    async def list_task_drafts(
        request: Request,
        project_id: str | None = None,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"drafts": TaskService(store).list_drafts(user.id, project_id=project_id)}

    @app.get("/tasks/drafts/{draft_id}", dependencies=[Depends(require_launch_token)])
    async def get_task_draft(
        draft_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"draft": TaskService(store).get_draft(user.id, draft_id)}

    @app.post("/tasks/drafts/{draft_id}/discard", dependencies=[Depends(require_launch_token)])
    async def discard_task_draft(
        draft_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return {"draft": TaskService(store).discard_draft(user.id, draft_id)}

    @app.post("/tasks/drafts/{draft_id}/confirm", dependencies=[Depends(require_launch_token)])
    async def confirm_task_draft(
        draft_id: str, body: TaskConfirmRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return TaskService(store).confirm_draft(
            user.id,
            draft_id,
            idempotency_key=body.idempotency_key,
            explicit_authorized=body.explicit_authorized,
        )

    @app.post("/tasks/resolve-command", dependencies=[Depends(require_launch_token)])
    async def resolve_task_command(body: TaskCommandRequest, request: Request) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return TaskService(store).resolve_command(
            user.id,
            body.task_id,
            command=body.command,
            idempotency_key=body.idempotency_key,
            result_summary=body.result_summary,
            note=body.note,
        )

    @app.get("/tasks", dependencies=[Depends(require_launch_token)])
    async def list_tasks(
        request: Request,
        scope: str = "all",
        status: str | None = None,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"tasks": TaskService(store).list_tasks(user.id, scope=scope, status=status)}

    @app.get("/tasks/{task_id}", dependencies=[Depends(require_launch_token)])
    async def get_task(
        task_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"task": TaskService(store).get_task(user.id, task_id)}

    @app.post("/tasks/{task_id}/actions", dependencies=[Depends(require_launch_token)])
    async def task_action(
        task_id: str, body: TaskActionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return TaskService(store).perform_action(
            user.id,
            task_id,
            action=body.action,
            idempotency_key=body.idempotency_key,
            expected_version=body.expected_version,
            note=body.note,
            checklist=body.checklist,
            result_summary=body.result_summary,
        )

    @app.get("/tasks/{task_id}/messages", dependencies=[Depends(require_launch_token)])
    async def list_task_messages(
        task_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"messages": TaskService(store).get_messages(user.id, task_id)}

    @app.post("/tasks/{task_id}/messages", dependencies=[Depends(require_launch_token)])
    async def post_task_message(
        task_id: str, body: TaskMessageRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return TaskService(store).post_message(
            user.id,
            task_id,
            content=body.content,
            idempotency_key=body.idempotency_key,
            kind=body.kind,
            attachments=body.attachments,
        )

    @app.post("/tasks/ai/claim", dependencies=[Depends(require_launch_token)])
    async def claim_ai_task(body: TaskAiClaimRequest, request: Request) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return TaskService(store).claim_next_ai_task(
            user.id, body.ai_user_id, idempotency_key=body.idempotency_key
        )

    @app.post("/tasks/{task_id}/ai-actions", dependencies=[Depends(require_launch_token)])
    async def process_ai_task_action(
        task_id: str, body: TaskAiActionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return TaskService(store).process_ai_action(
            user.id,
            body.ai_user_id,
            task_id,
            action=body.action,
            idempotency_key=body.idempotency_key,
            note=body.note,
            checklist=body.checklist,
            result_summary=body.result_summary,
        )

    @app.post("/tasks/timers/scan", dependencies=[Depends(require_launch_token)])
    async def scan_task_timers(body: JobActionRequest, request: Request) -> dict[str, object]:
        store, _context, _ = _owner(request, body.session_token)
        return TaskService(store).scan_timers()

    @app.get("/notifications", dependencies=[Depends(require_launch_token)])
    async def list_notifications(
        request: Request,
        unread_only: bool = False,
        limit: int = 100,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {
            "notifications": TaskService(store).list_notifications(
                user.id, unread_only=unread_only, limit=limit
            )
        }

    @app.post("/notifications/{notification_id}/read", dependencies=[Depends(require_launch_token)])
    async def mark_notification_read(
        notification_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return {"notification": TaskService(store).mark_notification_read(user.id, notification_id)}

    @app.get("/notifications/desktop", dependencies=[Depends(require_launch_token)])
    async def list_desktop_notifications(
        request: Request,
        limit: int = 20,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {
            "notifications": DesktopNotificationService(store).list_pending(user.id, limit=limit)
        }

    @app.post(
        "/notifications/desktop/{notification_id}/ack",
        dependencies=[Depends(require_launch_token)],
    )
    async def acknowledge_desktop_notification(
        notification_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return DesktopNotificationService(store).acknowledge(user.id, notification_id)

    # --- Step 10: isolated task snapshots, article review findings and adoption ---

    @app.post("/tasks/{task_id}/snapshot", dependencies=[Depends(require_launch_token)])
    async def prepare_task_snapshot(
        task_id: str, body: TaskSnapshotRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return TaskService(store).prepare_task_input_dataset(
            task_id,
            user.id,
            reference_document_ids=body.reference_document_ids,
            retention_policy=body.retention_policy,
        )

    @app.get("/tasks/{task_id}/snapshot", dependencies=[Depends(require_launch_token)])
    async def get_task_snapshot(
        task_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"snapshot": SnapshotService(store).snapshot_view(user.id, task_id)}

    @app.get("/tasks/{task_id}/review", dependencies=[Depends(require_launch_token)])
    async def get_task_review(
        task_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return ReviewService(store).get_review(user.id, task_id)

    @app.post("/tasks/{task_id}/review/analyze", dependencies=[Depends(require_launch_token)])
    async def analyze_task_review(
        task_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return ReviewService(store).analyze(user.id, task_id)

    @app.post("/tasks/{task_id}/review/findings", dependencies=[Depends(require_launch_token)])
    async def create_task_review_finding(
        task_id: str, body: TaskFindingRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return {
            "finding": ReviewService(store).create_finding(
                user.id,
                task_id,
                {
                    "location": body.location,
                    "excerpt": body.excerpt,
                    "category": body.category,
                    "severity": body.severity,
                    "explanation": body.explanation,
                    "suggestion": body.suggestion,
                    "evidence_ids": body.evidence_ids,
                    "verification_status": body.verification_status,
                },
            )
        }

    @app.post(
        "/tasks/{task_id}/review/findings/{finding_id}/decision",
        dependencies=[Depends(require_launch_token)],
    )
    async def decide_task_review_finding(
        task_id: str, finding_id: str, body: TaskFindingDecisionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return ReviewService(store).decide(
            user.id,
            task_id,
            finding_id,
            decision=body.decision,
            note=body.note,
        )

    @app.post("/tasks/{task_id}/review/adopt", dependencies=[Depends(require_launch_token)])
    async def adopt_task_review(
        task_id: str, body: TaskAdoptRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return ReviewService(store).adopt_accepted(
            user.id,
            task_id,
            base_hash=body.base_hash,
            new_text=body.new_text,
            note=body.note,
        )

    # --- Step 11a: memory correction and encrypted project export ---

    @app.post("/memory/entries/{entry_id}/correct", dependencies=[Depends(require_launch_token)])
    async def correct_memory_entry(
        entry_id: str, body: MemoryCorrectRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return MemoryCorrectionService(store).correct_entry(
            user.id, entry_id, new_text=body.new_text, reason=body.reason
        )

    @app.get("/memory/corrections", dependencies=[Depends(require_launch_token)])
    async def list_memory_corrections(
        request: Request,
        project_id: str | None = None,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {
            "corrections": MemoryCorrectionService(store).list_corrections(
                user.id, project_id=project_id
            )
        }

    @app.post("/exports", dependencies=[Depends(require_launch_token)])
    async def create_encrypted_export(
        body: MemoryExportRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return EncryptedExportService(store).export_project(
            user.id, body.project_id, passphrase=body.passphrase
        )

    @app.get("/exports", dependencies=[Depends(require_launch_token)])
    async def list_encrypted_exports(
        request: Request,
        project_id: str | None = None,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {
            "exports": EncryptedExportService(store).list_exports(user.id, project_id=project_id)
        }

    @app.get("/exports/{export_id}/download", dependencies=[Depends(require_launch_token)])
    async def download_encrypted_export(
        export_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> Response:
        store, user = _header_user(request, x_dushu_session)
        payload, archive_bytes = EncryptedExportService(store).download_export(user.id, export_id)
        return Response(
            content=archive_bytes,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{payload["filename"]}"'},
        )

    @app.post("/exports/{export_id}/verify", dependencies=[Depends(require_launch_token)])
    async def verify_encrypted_export(
        export_id: str, body: MemoryExportVerifyRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return EncryptedExportService(store).verify_export(
            user.id, export_id, passphrase=body.passphrase
        )

    # --- Step 11b: staged deletion receipts and restore replay ---

    @app.post("/documents/{document_id}/delete", dependencies=[Depends(require_launch_token)])
    async def delete_document(
        document_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return DeletionService(store).request_delete(user.id, document_id)

    @app.get("/deletions", dependencies=[Depends(require_launch_token)])
    async def list_deletion_receipts(
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"receipts": DeletionService(store).list_receipts(user.id)}

    @app.get("/deletions/{receipt_id}", dependencies=[Depends(require_launch_token)])
    async def get_deletion_receipt(
        receipt_id: str,
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"receipt": DeletionService(store).get_receipt(user.id, receipt_id)}

    @app.post("/deletions/{receipt_id}/retry", dependencies=[Depends(require_launch_token)])
    async def retry_deletion_receipt(
        receipt_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return DeletionService(store).retry_receipt(user.id, receipt_id)

    @app.post("/deletions/replay-restore", dependencies=[Depends(require_launch_token)])
    async def replay_deletion_ledger(body: JobActionRequest, request: Request) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return DeletionService(store).replay_ledger_on_restore(user.id)

    # --- SEC-004: file and connector restrictions ---

    @app.get("/connectors/policy", dependencies=[Depends(require_launch_token)])
    async def get_connector_policy(
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, _user = _header_user(request, x_dushu_session)
        policy = ConnectorPolicyStore(store.data_dir)
        return {**policy.describe(), "connectors": list_supported_connectors()}

    @app.patch("/connectors/policy", dependencies=[Depends(require_launch_token)])
    async def update_connector_policy(
        body: ConnectorPolicyUpdateRequest, request: Request
    ) -> dict[str, object]:
        store, context, _config = _owner(request, body.session_token)
        policy = ConnectorPolicyStore(store.data_dir)
        updated = policy.set_local_directory_allowlist(
            store, context.user.id, body.local_directory_allowlist
        )
        return {**updated, "connectors": list_supported_connectors()}

    @app.post("/connectors/authorize", dependencies=[Depends(require_launch_token)])
    async def authorize_connector_source(
        body: ConnectorAuthorizeRequest, request: Request
    ) -> dict[str, object]:
        store, context, _config = _session(request, body.session_token)
        policy = ConnectorPolicyStore(store.data_dir)
        return policy.authorize_import_source(
            store, context.user.id, body.source_type, body.source_uri
        )

    # --- SEC-004: end ---

    # --- A11: local model component catalog and downloads ---

    download_cancel_events: dict[str, threading.Event] = {}

    def _component_descriptors(config: SpaceConfig) -> list[dict[str, object]]:
        model_dir = Path(config.model_dir)
        model_dir.mkdir(parents=True, exist_ok=True)
        state_dir = Path(config.data_dir) / "models" / "state"
        return [
            component_descriptor(item, dest_dir=model_dir, state_dir=state_dir)
            for item in load_catalog_components(config.data_dir)
        ]

    @app.get("/models/components", dependencies=[Depends(require_launch_token)])
    async def list_model_components(
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        _store, _context, config = _session(request, x_dushu_session or "")
        descriptors = _component_descriptors(config)
        return {
            "components": descriptors,
            "local_model_usable": any(item["state"].get("usable") for item in descriptors),
        }

    @app.post("/models/components/register", dependencies=[Depends(require_launch_token)])
    async def register_model_component(
        body: ModelComponentRegisterRequest, request: Request
    ) -> dict[str, object]:
        store, context, config = _owner(request, body.session_token)
        component = ModelComponent(
            component_id=body.component_id,
            display_name=body.display_name,
            role=body.role,
            filename=body.filename,
            size_bytes=body.size_bytes,
            sha256=body.sha256.lower(),
            source_url=body.source_url,
        )
        register_catalog_component(store.data_dir, component)
        model_dir = Path(config.model_dir)
        model_dir.mkdir(parents=True, exist_ok=True)
        state_dir = Path(config.data_dir) / "models" / "state"
        return {
            "component": component_descriptor(component, dest_dir=model_dir, state_dir=state_dir),
            "registered_by": context.user.id,
        }

    @app.post(
        "/models/components/{component_id}/download", dependencies=[Depends(require_launch_token)]
    )
    async def download_model_component(
        component_id: str,
        body: JobActionRequest,
        request: Request,
        background_tasks: BackgroundTasks,
    ) -> dict[str, object]:
        store, _context, config = _owner(request, body.session_token)
        component = find_catalog_component(store.data_dir, component_id)
        if component is None:
            raise HTTPException(status_code=404, detail="model component not found")
        existing = download_cancel_events.get(component_id)
        if existing is not None and not existing.is_set():
            raise HTTPException(status_code=409, detail="download already running")
        cancel_event = threading.Event()
        download_cancel_events[component_id] = cancel_event
        model_dir = Path(config.model_dir)
        state_dir = Path(config.data_dir) / "models" / "state"

        def _run_download() -> None:
            try:
                download_component(
                    component,
                    dest_dir=model_dir,
                    state_dir=state_dir,
                    cancel_check=cancel_event.is_set,
                )
            except DushuError:
                # State (failed/cancelled) is persisted by download_component.
                pass
            finally:
                download_cancel_events.pop(component_id, None)

        background_tasks.add_task(_run_download)
        return {
            "started": True,
            "component": component_descriptor(component, dest_dir=model_dir, state_dir=state_dir),
        }

    @app.post(
        "/models/components/{component_id}/cancel", dependencies=[Depends(require_launch_token)]
    )
    async def cancel_model_component_download(
        component_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, _context, config = _owner(request, body.session_token)
        if find_catalog_component(store.data_dir, component_id) is None:
            raise HTTPException(status_code=404, detail="model component not found")
        event = download_cancel_events.get(component_id)
        if event is not None:
            event.set()
        model_dir = Path(config.model_dir)
        state_dir = Path(config.data_dir) / "models" / "state"
        component = find_catalog_component(store.data_dir, component_id)
        assert component is not None
        return {
            "cancelled": event is not None,
            "component": component_descriptor(component, dest_dir=model_dir, state_dir=state_dir),
        }

    # --- A11: end ---

    # --- Step 12a: encrypted consistent backup snapshots and retention ---

    @app.post("/backups", dependencies=[Depends(require_launch_token)])
    async def create_backup(body: BackupCreateRequest, request: Request) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return BackupService(store).create_backup(user.id, kind=body.kind)

    @app.get("/backups", dependencies=[Depends(require_launch_token)])
    async def list_backups(
        request: Request,
        kind: str | None = None,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return {"backups": BackupService(store).list_backups(user.id, kind=kind)}

    @app.post("/backups/{backup_id}/verify", dependencies=[Depends(require_launch_token)])
    async def verify_backup(
        backup_id: str, body: JobActionRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return BackupService(store).verify_backup(user.id, backup_id)

    @app.get("/backups/schedule", dependencies=[Depends(require_launch_token)])
    async def get_backup_schedule(
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        store, user = _header_user(request, x_dushu_session)
        return BackupService(store).schedule_status(user.id)

    @app.patch("/backups/schedule", dependencies=[Depends(require_launch_token)])
    async def update_backup_schedule(
        body: BackupScheduleUpdateRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return BackupService(store).update_schedule(
            user.id,
            enabled=body.enabled,
            paused=body.paused,
            daily_time_utc=body.daily_time_utc,
            weekly_day=body.weekly_day,
        )

    @app.post("/backups/schedule/run", dependencies=[Depends(require_launch_token)])
    async def run_scheduled_backup(body: JobActionRequest, request: Request) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return BackupService(store).run_scheduled_backup(user.id)

    # --- Step 12b: isolated restore with deletion-ledger replay ---

    @app.post("/backups/{backup_id}/restore", dependencies=[Depends(require_launch_token)])
    async def restore_backup(
        backup_id: str, body: BackupRestoreRequest, request: Request
    ) -> dict[str, object]:
        store, user = _header_user(request, body.session_token)
        return RestoreService(store).restore_backup(user.id, backup_id, body.target_dir)

    # --- A45: signed update verification, apply and combined rollback ---

    @app.get("/updates/config", dependencies=[Depends(require_launch_token)])
    async def get_update_config(
        request: Request,
        x_dushu_session: Annotated[str | None, Header(alias="X-Dushu-Session")] = None,
    ) -> dict[str, object]:
        _store, context, _config = _owner(request, x_dushu_session or "")
        public_key = configured_update_public_key()
        pins = configured_update_pins()
        return {
            "owner_user_id": context.user.id,
            "signature_configured": public_key is not None,
            "pins_configured": pins is not None,
            "pinned_versions": pins,
            "update_format": "dushu-update-v1",
            "requires_offline_signature": True,
        }

    @app.post("/updates/verify", dependencies=[Depends(require_launch_token)])
    async def verify_update(body: UpdateVerifyRequest, request: Request) -> dict[str, object]:
        store, context, _config = _owner(request, body.session_token)
        public_key = configured_update_public_key()
        if public_key is None:
            raise HTTPException(status_code=409, detail="update public key is not configured")
        result = UpdateService(store).verify_update(
            context.user.id,
            body.bundle_dir,
            public_key=public_key,
            pinned_versions=configured_update_pins(),
        )
        result.pop("manifest", None)
        return result

    @app.post("/updates/apply", dependencies=[Depends(require_launch_token)])
    async def apply_update(body: UpdateApplyRequest, request: Request) -> dict[str, object]:
        store, context, _config = _owner(request, body.session_token)
        public_key = configured_update_public_key()
        if public_key is None:
            raise HTTPException(status_code=409, detail="update public key is not configured")
        try:
            return UpdateService(store).apply_update(
                context.user.id,
                body.bundle_dir,
                public_key=public_key,
                active_app_dir=body.active_app_dir,
                pinned_versions=configured_update_pins(),
            )
        except UpdateFailedRolledBack as exc:
            return JSONResponse(
                status_code=409,
                content={
                    "error": {"code": exc.code, "message": exc.message},
                    "result": exc.result,
                },
            )

    return app


def _probe_writable(data_dir) -> bool:
    probe = data_dir / ".write-probe"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False
