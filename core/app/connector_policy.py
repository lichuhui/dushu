"""File and connector restrictions (SEC-004).

P0 deliberately keeps the import boundary narrow: uploads are the only default import path,
local directories must be explicitly allowlisted by the owner, and arbitrary URLs, database
connections and raw Cypher are permanently disabled. The policy is persisted as a small JSON
file inside the core-owned data directory so the UI and tests can inspect the current state.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.errors import ConnectorRestrictedError, ForbiddenError, ValidationError
from app.models import User
from app.storage import MetadataStore, record_audit

POLICY_FILE = "connector-policy.json"
MAX_ALLOWLIST_ENTRIES = 32

DISABLED_CONNECTORS = ("url", "http", "https", "database", "sqlite", "postgres", "mysql", "cypher")


def _default_policy() -> dict[str, object]:
    return {
        "version": 1,
        "upload_import_enabled": True,
        "local_directory_allowlist": [],
        "arbitrary_url_enabled": False,
        "database_connections_enabled": False,
        "raw_cypher_enabled": False,
    }


class ConnectorPolicyStore:
    """Owner-managed allowlist plus hard defaults for disabled connector classes."""

    def __init__(self, data_dir: Path | str) -> None:
        self.data_dir = Path(data_dir)
        self.path = self.data_dir / POLICY_FILE

    def load(self) -> dict[str, object]:
        policy = _default_policy()
        if not self.path.exists():
            return policy
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValidationError("连接器策略文件损坏, 请重新设置本地目录白名单") from exc
        if isinstance(raw, dict):
            allowlist = raw.get("local_directory_allowlist")
            if isinstance(allowlist, list):
                policy["local_directory_allowlist"] = [
                    str(item) for item in allowlist if isinstance(item, str)
                ]
            policy["upload_import_enabled"] = bool(raw.get("upload_import_enabled", True))
        # These three switches are intentionally never read from disk and cannot be turned on.
        policy["arbitrary_url_enabled"] = False
        policy["database_connections_enabled"] = False
        policy["raw_cypher_enabled"] = False
        return policy

    def _save(self, policy: dict[str, object]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(
                {
                    "version": 1,
                    "upload_import_enabled": bool(policy["upload_import_enabled"]),
                    "local_directory_allowlist": list(policy["local_directory_allowlist"]),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        tmp.replace(self.path)

    def describe(self) -> dict[str, object]:
        policy = self.load()
        allowlist = list(policy["local_directory_allowlist"])
        return {
            "upload_import_enabled": bool(policy["upload_import_enabled"]),
            "local_directory_allowlist": allowlist,
            "arbitrary_url_enabled": False,
            "database_connections_enabled": False,
            "raw_cypher_enabled": False,
            "allowed_import_sources": ["upload"] + (["local_directory"] if allowlist else []),
            "disabled_connectors": list(DISABLED_CONNECTORS),
        }

    def _require_owner(self, store: MetadataStore, actor_user_id: str) -> User:
        with store.session() as db:
            user = db.get(User, actor_user_id)
            if user is None or user.disabled or not user.is_owner or user.kind != "human":
                raise ForbiddenError("只有空间所有者可以修改连接器白名单")
            return user

    def set_local_directory_allowlist(
        self, store: MetadataStore, actor_user_id: str, directories: list[str]
    ) -> dict[str, object]:
        self._require_owner(store, actor_user_id)
        if len(directories) > MAX_ALLOWLIST_ENTRIES:
            raise ValidationError(f"本地目录白名单最多 {MAX_ALLOWLIST_ENTRIES} 项")
        normalized: list[str] = []
        for raw in directories:
            value = str(raw or "").strip()
            if not value:
                continue
            candidate = Path(value)
            if not candidate.is_absolute():
                raise ValidationError("本地目录白名单必须是绝对路径")
            resolved = candidate.resolve()
            if resolved.parent == resolved:
                raise ValidationError("不能把磁盘根目录加入白名单")
            if not resolved.exists() or not resolved.is_dir():
                raise ValidationError("本地目录白名单中的路径必须是已存在的目录")
            text = str(resolved)
            if text not in normalized:
                normalized.append(text)
        policy = self.load()
        policy["local_directory_allowlist"] = normalized
        self._save(policy)
        with store.session() as db:
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="connector.policy.update",
                target_type="connector_policy",
                outcome="ok",
                detail={"kind": "connector_policy", "entry_count": len(normalized)},
            )
        return self.describe()

    def authorize_import_source(
        self,
        store: MetadataStore,
        actor_user_id: str,
        source_type: str,
        source_uri: str | None = None,
    ) -> dict[str, object]:
        with store.session() as db:
            user = db.get(User, actor_user_id)
            if user is None or user.disabled:
                raise ForbiddenError("unknown or disabled user")
        policy = self.load()
        normalized = str(source_type or "").strip().lower()
        if normalized in DISABLED_CONNECTORS:
            raise ConnectorRestrictedError("P0 已禁用任意 URL、数据库连接和原始 Cypher 导入")
        if normalized == "upload":
            if not bool(policy["upload_import_enabled"]):
                raise ConnectorRestrictedError("上传导入已被管理员关闭")
            return {"allowed": True, "source_type": "upload"}
        if normalized in {"local_directory", "local_dir"}:
            allowlist = list(policy["local_directory_allowlist"])
            if not source_uri or not allowlist:
                raise ConnectorRestrictedError("该目录不在本地白名单中")
            candidate = Path(str(source_uri)).resolve()
            for root_text in allowlist:
                root = Path(root_text).resolve()
                try:
                    candidate.relative_to(root)
                except ValueError:
                    continue
                if candidate.exists() and candidate.is_dir():
                    return {"allowed": True, "source_type": "local_directory"}
            raise ConnectorRestrictedError("该目录不在本地白名单中")
        raise ValidationError("不支持的导入来源类型")

    def require_upload_import(self) -> None:
        if not bool(self.load()["upload_import_enabled"]):
            raise ConnectorRestrictedError("上传导入已被管理员关闭")

    def reject_raw_cypher(self, _query: str | None = None) -> None:
        raise ConnectorRestrictedError("P0 禁止通过 API 执行原始 Cypher")


def connector_policy_for(store: MetadataStore) -> ConnectorPolicyStore:
    return ConnectorPolicyStore(store.data_dir)


def list_supported_connectors() -> list[dict[str, object]]:
    return [
        {"id": "upload", "label": "本机文件上传", "enabled": True, "default": True},
        {"id": "local_directory", "label": "本地目录(白名单)", "enabled": True, "default": False},
        {"id": "url", "label": "任意 URL", "enabled": False, "default": False},
        {"id": "database", "label": "外部数据库连接", "enabled": False, "default": False},
        {"id": "cypher", "label": "原始 Cypher", "enabled": False, "default": False},
    ]
