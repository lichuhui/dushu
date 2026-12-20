"""First-run initialization, self-tests, privacy settings and account switching (Step 04)."""

from __future__ import annotations

import base64
import json
import os
import platform
import shutil
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import func, select

from app import auth
from app.errors import (
    ConflictError,
    InsufficientDiskError,
    InvalidCredentialsError,
    NotFoundError,
    SelfTestError,
    ValidationError,
)
from app.model_components import component_descriptor, load_catalog_components
from app.model_policy import GatewayPolicy
from app.models import AuditEvent, Dataset, User
from app.storage import MetadataStore, record_audit

SPACE_CONFIG_NAME = "space-config.json"
SPACE_CONFIG_VERSION = 1
DEFAULT_CLOUD_PROVIDER = "openai"
DEFAULT_CLOUD_MODEL = "gpt-4.1"
DEFAULT_CLOUD_AUTH_METHOD = "api_key"
# Known providers offered by the UI. Custom provider names are also accepted and stored as-is.
# Credentials are never written to space-config.json; they are encrypted separately.
CLOUD_PROVIDER_IDS = (
    "openai",
    "anthropic",
    "google",
    "xai",
    "deepseek",
    "qwen",
    "zhipu",
    "moonshot",
    "doubao",
    "baidu",
    "hunyuan",
    "minimax",
    "mistral",
    "cohere",
    "openrouter",
    "siliconflow",
)
CLOUD_AUTH_METHODS = ("login", "api_key")
CLOUD_CREDENTIALS_NAME = "cloud-credentials.json"
CLOUD_CREDENTIAL_AAD = b"dushu-cloud-credentials-v1"


def _normalize_cloud_provider(value: object) -> str:
    provider = str(value or "").strip()
    if not provider or len(provider) > 80 or any(ord(ch) < 32 for ch in provider):
        raise ValidationError("云端模型商名称无效")
    if provider in CLOUD_PROVIDER_IDS:
        return provider
    if provider.lower() in CLOUD_PROVIDER_IDS:
        return provider.lower()
    return provider


def _normalize_cloud_model(value: object) -> str:
    model = str(value or "").strip()
    if not model or len(model) > 128 or any(ord(ch) < 32 for ch in model):
        raise ValidationError("云端模型名称无效")
    return model


def _normalize_cloud_auth_method(value: object) -> str:
    method = str(value or "").strip().lower()
    if method not in CLOUD_AUTH_METHODS:
        raise ValidationError("云端认证方式无效")
    return method


def _cloud_credentials_path(store: MetadataStore) -> Path:
    return Path(store.data_dir) / "keys" / CLOUD_CREDENTIALS_NAME


def _save_cloud_credentials(store: MetadataStore, record: dict) -> None:
    path = _cloud_credentials_path(store)
    path.parent.mkdir(parents=True, exist_ok=True)
    nonce = os.urandom(12)
    ciphertext = AESGCM(store.key).encrypt(
        nonce,
        json.dumps(record, ensure_ascii=False).encode("utf-8"),
        CLOUD_CREDENTIAL_AAD,
    )
    payload = {
        "version": 1,
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
    }
    fd, name = tempfile.mkstemp(prefix=".cloud-credentials-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _load_cloud_credentials(store: MetadataStore) -> dict:
    path = _cloud_credentials_path(store)
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        nonce = base64.b64decode(payload["nonce"])
        ciphertext = base64.b64decode(payload["ciphertext"])
        plain = AESGCM(store.key).decrypt(nonce, ciphertext, CLOUD_CREDENTIAL_AAD)
        value = json.loads(plain.decode("utf-8"))
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _delete_cloud_credentials(store: MetadataStore) -> None:
    try:
        _cloud_credentials_path(store).unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass


def _credential_matches(record: dict, config: SpaceConfig) -> bool:
    return (
        record.get("provider") == config.cloud_provider
        and record.get("auth_method") == config.cloud_auth_method
    )


def _credential_configured(record: dict, config: SpaceConfig) -> bool:
    if not _credential_matches(record, config):
        return False
    if config.cloud_auth_method == "api_key":
        return bool(str(record.get("api_key") or "").strip())
    return bool(
        str(record.get("account") or "").strip() and str(record.get("password") or "").strip()
    )


def _persist_cloud_credentials(
    store: MetadataStore,
    config: SpaceConfig,
    *,
    api_key: str | None = None,
    login_account: str | None = None,
    login_password: str | None = None,
) -> None:
    clean_key = str(api_key or "").strip()
    clean_account = str(login_account or "").strip()
    clean_password = str(login_password or "")
    if config.cloud_auth_method == "api_key":
        if not clean_key:
            if not _credential_configured(_load_cloud_credentials(store), config):
                return
            return
        if len(clean_key) > 512 or any(ord(ch) < 32 for ch in clean_key):
            raise ValidationError("API Key 格式无效")
        _save_cloud_credentials(
            store,
            {
                "provider": config.cloud_provider,
                "auth_method": "api_key",
                "api_key": clean_key,
            },
        )
        return
    existing = _load_cloud_credentials(store)
    if not _credential_matches(existing, config):
        existing = {}
    if clean_account and not clean_password:
        existing_account = str(existing.get("account") or "")
        if existing_account and existing_account != clean_account:
            raise ValidationError("请填写登录密码")
    next_account = clean_account or str(existing.get("account") or "")
    next_password = clean_password or str(existing.get("password") or "")
    if not next_account and not next_password:
        return
    if not next_account or not next_password:
        raise ValidationError("请同时填写登录账号和登录密码")
    _save_cloud_credentials(
        store,
        {
            "provider": config.cloud_provider,
            "auth_method": "login",
            "account": next_account,
            "password": next_password,
        },
    )


STORAGE_MODES = ("local", "cloud_allowed")
MIN_FREE_BYTES_DEFAULT = 256 * 1024 * 1024


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class SpaceConfig:
    version: int
    initialized_at: str
    owner_id: str
    owner_display_name: str
    storage_mode: str
    data_dir: str
    backup_dir: str
    model_dir: str
    log_dir: str
    cloud_route_enabled: bool
    l1_cloud_authorized: bool
    local_model_ready: bool
    cloud_provider: str = DEFAULT_CLOUD_PROVIDER
    cloud_model: str = DEFAULT_CLOUD_MODEL
    cloud_auth_method: str = DEFAULT_CLOUD_AUTH_METHOD
    cloud_login_account: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> SpaceConfig:
        required = {
            "version",
            "initialized_at",
            "owner_id",
            "owner_display_name",
            "storage_mode",
            "data_dir",
            "backup_dir",
            "model_dir",
            "log_dir",
            "cloud_route_enabled",
            "l1_cloud_authorized",
            "local_model_ready",
        }
        missing = required - set(data)
        if missing:
            raise ValidationError("空间配置缺少必要字段, 请重新初始化或恢复备份. ")
        if data["storage_mode"] not in STORAGE_MODES:
            raise ValidationError("未知的存储模式")
        values = {key: data[key] for key in required}
        # Older space configs predate cloud provider/model selection: default safely instead of
        # rejecting the whole config as corrupt.
        values["cloud_provider"] = _normalize_cloud_provider(
            data.get("cloud_provider") or DEFAULT_CLOUD_PROVIDER
        )
        values["cloud_model"] = _normalize_cloud_model(
            data.get("cloud_model") or DEFAULT_CLOUD_MODEL
        )
        values["cloud_auth_method"] = _normalize_cloud_auth_method(
            data.get("cloud_auth_method") or DEFAULT_CLOUD_AUTH_METHOD
        )
        values["cloud_login_account"] = str(data.get("cloud_login_account") or "").strip()[:320]
        return cls(**values)

    def policy(self, *, model_name: str = "local-default") -> GatewayPolicy:
        return GatewayPolicy(
            local_model_ready=self.local_model_ready,
            cloud_route_enabled=self.cloud_route_enabled,
            l1_cloud_authorized=self.l1_cloud_authorized,
            model_name=model_name,
        )


def config_path(data_dir: Path | str) -> Path:
    return Path(data_dir) / SPACE_CONFIG_NAME


def load_space_config(data_dir: Path | str) -> SpaceConfig | None:
    path = config_path(data_dir)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return SpaceConfig.from_dict(payload)
    except (OSError, json.JSONDecodeError, TypeError, ValidationError) as exc:
        raise ValidationError("空间配置损坏, 无法读取; 请从备份恢复或重新初始化. ") from exc


def _atomic_write_config(path: Path, config: SpaceConfig) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".space-config-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(config.to_dict(), handle, ensure_ascii=False, indent=2, sort_keys=True)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _ensure_writable(directory: Path) -> bool:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / f".probe-{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def run_compatibility_checks(
    data_dir: Path | str, *, min_free_bytes: int = MIN_FREE_BYTES_DEFAULT
) -> dict:
    """Checks required before initialization; never mutates user data."""

    base = Path(data_dir)
    checks: list[dict] = []
    python_ok = sys.version_info[:2] == (3, 12)
    python_version = (
        f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    )
    checks.append(
        {
            "name": "python",
            "ok": python_ok,
            "detail": python_version,
            "message": None if python_ok else "需要私有 Python 3.12 运行时",
        }
    )
    arch_ok = platform.machine().lower() in ("amd64", "x86_64")
    checks.append(
        {
            "name": "architecture",
            "ok": arch_ok,
            "detail": platform.machine(),
            "message": None if arch_ok else "当前版本仅支持 Windows 11 x64. ",
        }
    )
    try:
        base.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(base).free
    except OSError as exc:
        free = 0
        disk_message = f"无法检查磁盘空间: {type(exc).__name__}. "
    else:
        disk_message = (
            None
            if free >= min_free_bytes
            else f"磁盘剩余空间不足(至少需要 {min_free_bytes // (1024 * 1024)} MB), 请清理后重试. "
        )
    checks.append(
        {
            "name": "disk_space",
            "ok": free >= min_free_bytes,
            "detail": {"free_bytes": free, "required_bytes": min_free_bytes},
            "message": disk_message,
        }
    )
    writable = _ensure_writable(base)
    checks.append(
        {
            "name": "data_dir_writable",
            "ok": writable,
            "detail": str(base),
            "message": None if writable else "数据目录不可写, 请选择有写权限的位置. ",
        }
    )
    ok = all(bool(item["ok"]) for item in checks)
    return {
        "ok": ok,
        "checks": checks,
        "message": None if ok else "; ".join(str(c["message"]) for c in checks if c["message"]),
    }


def run_storage_self_test(store: MetadataStore, data_dir: Path | str) -> dict:
    """Write/read/delete probe + metadata health + key check; returns actionable result."""

    started = time.monotonic()
    base = Path(data_dir)
    checks: list[dict] = []
    try:
        base.mkdir(parents=True, exist_ok=True)
        probe = base / f".storage-self-test-{os.getpid()}"
        payload = b"dushu-storage-self-test-v1"
        probe.write_bytes(payload)
        read_back = probe.read_bytes()
        probe.unlink()
        checks.append({"name": "read_write_probe", "ok": read_back == payload})
    except OSError as exc:
        checks.append(
            {
                "name": "read_write_probe",
                "ok": False,
                "message": f"数据目录写入失败: {type(exc).__name__}. ",
            }
        )
    try:
        metadata_ok = store.check_health()
    except Exception:
        metadata_ok = False
    checks.append(
        {
            "name": "metadata_store",
            "ok": metadata_ok,
            "message": None if metadata_ok else "元数据数据库不可用. ",
        }
    )
    key_ok = store.key_path.exists() and len(store.key) == 32
    checks.append(
        {
            "name": "local_key",
            "ok": key_ok,
            "message": None if key_ok else "本地加密密钥不可用. ",
        }
    )
    ok = all(item["ok"] for item in checks)
    return {
        "ok": ok,
        "checks": checks,
        "duration_ms": int((time.monotonic() - started) * 1000),
        "message": None
        if ok
        else "; ".join(str(c.get("message")) for c in checks if c.get("message")),
    }


def run_model_self_test(config: SpaceConfig | None = None) -> dict:
    """Model availability is reported truthfully but never blocks non-AI management."""

    if config is None or not config.model_dir:
        return {
            "usable": False,
            "message": "尚未初始化本地模型目录; 非 AI 管理功能仍可使用. ",
            "components": [],
        }
    model_dir = Path(config.model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    components = [
        component_descriptor(
            item, dest_dir=model_dir, state_dir=Path(config.data_dir) / "models" / "state"
        )
        for item in load_catalog_components(config.data_dir)
    ]
    usable = any(item["state"].get("usable") for item in components)
    return {
        "usable": bool(usable),
        "message": None
        if usable
        else "本地模型尚未安装或未加载; 离线问答不可用, 但资料管理和权限等非 AI 功能正常. ",
        "components": components,
    }


def initialize_space(
    store: MetadataStore,
    *,
    owner_email: str,
    owner_password: str,
    display_name: str,
    storage_mode: str = "local",
    data_dir: Path | str | None = None,
    backup_dir: Path | str | None = None,
    model_dir: Path | str | None = None,
    log_dir: Path | str | None = None,
    cloud_provider: str = DEFAULT_CLOUD_PROVIDER,
    cloud_model: str = DEFAULT_CLOUD_MODEL,
    cloud_auth_method: str = DEFAULT_CLOUD_AUTH_METHOD,
    cloud_api_key: str | None = None,
    cloud_login_account: str | None = None,
    cloud_login_password: str | None = None,
    min_free_bytes: int = MIN_FREE_BYTES_DEFAULT,
) -> dict:
    """One-time owner initialization with directories, checks and self-tests."""

    if storage_mode not in STORAGE_MODES:
        raise ValidationError("storage_mode must be 'local' or 'cloud_allowed'")
    cloud_provider = _normalize_cloud_provider(cloud_provider)
    cloud_model = _normalize_cloud_model(cloud_model)
    cloud_auth_method = _normalize_cloud_auth_method(cloud_auth_method)
    login_account = str(cloud_login_account or "").strip()
    if len(login_account) > 320 or any(ord(ch) < 32 for ch in login_account):
        raise ValidationError("登录账号格式无效")
    if login_account and not str(cloud_login_password or ""):
        raise ValidationError("请填写登录密码")
    api_key_value = str(cloud_api_key or "").strip()
    if api_key_value and (len(api_key_value) > 512 or any(ord(ch) < 32 for ch in api_key_value)):
        raise ValidationError("API Key 格式无效")
    base = Path(data_dir) if data_dir is not None else store.data_dir
    if load_space_config(base) is not None:
        raise ConflictError("空间已经初始化; 如需切换账号请登录, 不要重复初始化. ")
    with store.session() as db:
        existing_users = db.scalar(select(func.count()).select_from(User))
    if existing_users:
        raise ConflictError("空间已经存在账号; 如需切换账号请登录, 不要重复初始化. ")

    compatibility = run_compatibility_checks(base, min_free_bytes=min_free_bytes)
    if not compatibility["ok"]:
        raise InsufficientDiskError(compatibility["message"] or "兼容性检查未通过")

    paths = {
        "data_dir": base,
        "backup_dir": Path(backup_dir) if backup_dir is not None else base / "backups",
        "model_dir": Path(model_dir) if model_dir is not None else base / "models",
        "log_dir": Path(log_dir) if log_dir is not None else base / "logs",
    }
    for key, directory in paths.items():
        if not _ensure_writable(directory):
            raise SelfTestError(f"{key} 不可写, 请选择有写权限的位置后重试. ")

    storage_test = run_storage_self_test(store, base)
    if not storage_test["ok"]:
        raise SelfTestError(storage_test["message"] or "存储自检失败")

    owner = auth.bootstrap_owner(
        store, email=owner_email, password=owner_password, display_name=display_name
    )
    cloud_allowed = storage_mode == "cloud_allowed"
    config = SpaceConfig(
        version=SPACE_CONFIG_VERSION,
        initialized_at=_utc_now(),
        owner_id=owner.id,
        owner_display_name=owner.display_name,
        storage_mode=storage_mode,
        data_dir=str(base.resolve()),
        backup_dir=str(paths["backup_dir"].resolve()),
        model_dir=str(paths["model_dir"].resolve()),
        log_dir=str(paths["log_dir"].resolve()),
        cloud_route_enabled=cloud_allowed,
        l1_cloud_authorized=cloud_allowed,
        local_model_ready=False,
        cloud_provider=cloud_provider,
        cloud_model=cloud_model,
        cloud_auth_method=cloud_auth_method,
        cloud_login_account=login_account,
    )
    model_test = run_model_self_test(config)
    _atomic_write_config(config_path(base), config)
    _persist_cloud_credentials(
        store,
        config,
        api_key=api_key_value or None,
        login_account=login_account or None,
        login_password=cloud_login_password if cloud_auth_method == "login" else None,
    )
    with store.session() as db:
        record_audit(
            db,
            actor_user_id=owner.id,
            action="onboarding.initialize",
            target_type="space",
            target_id=owner.id,
            outcome="ok",
            detail={
                "kind": storage_mode,
                "status": "initialized",
                "reason": "first_run",
                "version": SPACE_CONFIG_VERSION,
            },
        )
    return {
        "config": config,
        "owner": owner,
        "compatibility": compatibility,
        "storage_self_test": storage_test,
        "model_self_test": model_test,
    }


def update_privacy_settings(
    store: MetadataStore,
    config: SpaceConfig,
    *,
    storage_mode: str | None = None,
    cloud_route_enabled: bool | None = None,
    l1_cloud_authorized: bool | None = None,
    local_model_ready: bool | None = None,
    cloud_provider: str | None = None,
    cloud_model: str | None = None,
    cloud_auth_method: str | None = None,
    cloud_api_key: str | None = None,
    cloud_login_account: str | None = None,
    cloud_login_password: str | None = None,
    clear_cloud_credentials: bool = False,
) -> SpaceConfig:
    """Owner-controlled privacy switches persisted in the space config."""

    if storage_mode is not None and storage_mode not in STORAGE_MODES:
        raise ValidationError("storage_mode must be 'local' or 'cloud_allowed'")
    new_provider = (
        config.cloud_provider
        if cloud_provider is None
        else _normalize_cloud_provider(cloud_provider)
    )
    new_cloud_model = (
        config.cloud_model if cloud_model is None else _normalize_cloud_model(cloud_model)
    )
    new_auth_method = (
        config.cloud_auth_method
        if cloud_auth_method is None
        else _normalize_cloud_auth_method(cloud_auth_method)
    )
    new_login_account = (
        config.cloud_login_account
        if cloud_login_account is None
        else str(cloud_login_account).strip()
    )
    if (
        cloud_provider is not None
        and new_provider != config.cloud_provider
        and cloud_login_account is None
    ):
        new_login_account = ""
    if len(new_login_account) > 320 or any(ord(ch) < 32 for ch in new_login_account):
        raise ValidationError("登录账号格式无效")
    api_key_value = None if cloud_api_key is None else str(cloud_api_key).strip()
    if api_key_value is not None and (
        len(api_key_value) > 512 or any(ord(ch) < 32 for ch in api_key_value)
    ):
        raise ValidationError("API Key 格式无效")
    password_value = None if cloud_login_password is None else str(cloud_login_password)
    if new_auth_method == "login" and password_value and len(password_value) > 512:
        raise ValidationError("登录密码格式无效")
    if clear_cloud_credentials:
        _delete_cloud_credentials(store)
    new_mode = storage_mode if storage_mode is not None else config.storage_mode
    cloud_enabled = (
        config.cloud_route_enabled if cloud_route_enabled is None else cloud_route_enabled
    )
    l1_authorized = (
        config.l1_cloud_authorized if l1_cloud_authorized is None else l1_cloud_authorized
    )
    if new_mode == "local":
        # Keeping storage local is an explicit hard denial, not just a label.
        cloud_enabled = False
        l1_authorized = False
    elif cloud_route_enabled is None and storage_mode == "cloud_allowed":
        cloud_enabled = True
    updated = SpaceConfig(
        **{
            **config.to_dict(),
            "storage_mode": new_mode,
            "cloud_route_enabled": bool(cloud_enabled),
            "l1_cloud_authorized": bool(l1_authorized),
            "local_model_ready": config.local_model_ready
            if local_model_ready is None
            else bool(local_model_ready),
            "cloud_provider": new_provider,
            "cloud_model": new_cloud_model,
            "cloud_auth_method": new_auth_method,
            "cloud_login_account": new_login_account,
        }
    )
    if not clear_cloud_credentials and (
        (api_key_value is not None and api_key_value)
        or (password_value is not None and password_value)
        or (cloud_login_account is not None and new_login_account)
    ):
        _persist_cloud_credentials(
            store,
            updated,
            api_key=api_key_value,
            login_account=cloud_login_account,
            login_password=password_value,
        )
    _atomic_write_config(config_path(updated.data_dir), updated)
    with store.session() as db:
        record_audit(
            db,
            actor_user_id=updated.owner_id,
            action="privacy.settings.update",
            target_type="space",
            target_id=updated.owner_id,
            outcome="ok",
            detail={
                "kind": updated.storage_mode,
                "status": "updated",
                "authorized": updated.cloud_route_enabled,
                "reason": "privacy_settings",
            },
        )
    return updated


def update_backup_directory(
    store: MetadataStore, config: SpaceConfig, backup_dir: str
) -> SpaceConfig:
    """Owner-controlled relocation of the local backup directory."""

    raw = str(backup_dir or "").strip()
    if not raw:
        raise ValidationError("备份目录不能为空")
    target = Path(raw)
    if not target.is_absolute():
        raise ValidationError("备份目录必须是绝对路径")
    resolved = target.resolve()
    data_dir = Path(config.data_dir).resolve()
    if resolved == data_dir:
        raise ValidationError("备份目录不能与主数据目录相同")
    if resolved.exists() and not resolved.is_dir():
        raise ValidationError("备份目录必须是文件夹")
    if not _ensure_writable(resolved):
        raise ValidationError("备份目录不可写, 请选择有写权限的位置")
    updated = SpaceConfig(**{**config.to_dict(), "backup_dir": str(resolved)})
    _atomic_write_config(config_path(updated.data_dir), updated)
    with store.session() as db:
        record_audit(
            db,
            actor_user_id=updated.owner_id,
            action="storage.backup_dir.update",
            target_type="space",
            target_id=updated.owner_id,
            outcome="ok",
            detail={"status": "updated", "reason": "backup_directory"},
        )
    return updated


def privacy_summary(store: MetadataStore, config: SpaceConfig) -> dict:
    """Typed payload for the 08-privacy screen: live settings, model state, counts, audit."""

    with store.session() as db:
        dataset_count = db.scalar(select(func.count()).select_from(Dataset)) or 0
        events = list(
            db.scalars(
                select(AuditEvent)
                .where(AuditEvent.action.in_(["gateway.egress", "privacy.settings.update"]))
                .order_by(AuditEvent.created_at.desc())
                .limit(20)
            )
        )
    model_dir = Path(config.model_dir)
    state_dir = Path(config.data_dir) / "models" / "state"
    components = [
        component_descriptor(item, dest_dir=model_dir, state_dir=state_dir)
        for item in load_catalog_components(config.data_dir)
    ]
    return {
        "storage_mode": config.storage_mode,
        "cloud_route_enabled": config.cloud_route_enabled,
        "l1_cloud_authorized": config.l1_cloud_authorized,
        "cloud_provider": config.cloud_provider,
        "cloud_model": config.cloud_model,
        "cloud_auth_method": config.cloud_auth_method,
        "cloud_login_account": config.cloud_login_account,
        "cloud_credential_configured": _credential_configured(
            _load_cloud_credentials(store), config
        ),
        "local_model_ready": config.local_model_ready,
        "local_model_usable": run_model_self_test(config)["usable"],
        "data_dir": config.data_dir,
        "backup_dir": config.backup_dir,
        "model_dir": config.model_dir,
        "log_dir": config.log_dir,
        "dataset_count": dataset_count,
        "components": components,
        "recent_events": [
            {
                "action": event.action,
                "outcome": event.outcome,
                "detail": event.detail,
                "created_at": event.created_at.isoformat() if event.created_at else None,
            }
            for event in events
        ],
    }


def create_local_account(
    store: MetadataStore,
    *,
    actor_user_id: str,
    email: str,
    password: str,
    display_name: str,
) -> User:
    """Owner creates another independent human account on the same device."""

    return auth.create_member(
        store,
        actor_user_id=actor_user_id,
        email=email,
        password=password,
        display_name=display_name,
    )


def logout(store: MetadataStore, token: str) -> bool:
    """Revoke the current session token (logout/lock); unknown tokens are a no-op."""

    try:
        context = auth.resolve_session(store, token)
    except Exception:
        return False
    auth.revoke_session(
        store, session_id=context.session.id, actor_user_id=context.user.id, reason="logout"
    )
    return True


def switch_account(
    store: MetadataStore,
    *,
    previous_token: str | None,
    email: str,
    password: str,
    ttl_hours: int = 12,
) -> auth.SessionToken:
    """Log out the previous same-device session, then authenticate the other account."""

    if previous_token:
        logout(store, previous_token)
    try:
        return auth.authenticate(store, email=email, password=password, ttl_hours=ttl_hours)
    except InvalidCredentialsError:
        raise


def require_authenticated(store: MetadataStore, token: str) -> User:
    """Resolve an authenticated human account (any active local account)."""

    context = auth.resolve_session(store, token)
    user = context.user
    if user.disabled:
        raise InvalidCredentialsError("账号不可用")
    return user


def message_namespace(user_id: str, conversation_id: str) -> str:
    """Stable, later-compatible message namespace scoped to one account."""

    if not user_id or not conversation_id:
        raise ValidationError("user id and conversation id are required")
    return f"u:{user_id}:c:{conversation_id}"


def space_directories(config: SpaceConfig) -> dict[str, str]:
    return {
        "data": config.data_dir,
        "backup": config.backup_dir,
        "model": config.model_dir,
        "log": config.log_dir,
    }


def ensure_config(store: MetadataStore) -> SpaceConfig:
    config = load_space_config(store.data_dir)
    if config is None:
        raise NotFoundError("空间尚未初始化, 请先完成首次设置. ")
    return config
