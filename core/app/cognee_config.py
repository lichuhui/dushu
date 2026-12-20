"""Process environment and on-disk layout for the pinned Cognee runtime.

Cognee 1.6.16 reads most settings from environment variables and caches several
config objects at import time (``get_base_config`` is ``lru_cache``d).  The
adapter therefore calls :func:`configure_cognee_environment` once, before
importing Cognee, and tests treat a single configured data directory as a
process-wide runtime.

All paths are redirected under the Dushu data directory so Cognee never writes
into site-packages or the user's home.  Backend access control is forced on,
tracing/telemetry are off, and Cognee's file envelope encryption is enabled
with its key kept in a DPAPI-protected key file (same facility as the
metadata key).
"""

from __future__ import annotations

import base64
import importlib.metadata
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from app.crypto import KEY_BYTES, load_or_create_key

COGNEE_VERSION = "1.6.16"


@dataclass(frozen=True)
class CogneePaths:
    data_root: str
    system_root: str
    cache_root: str
    logs_root: str
    file_key_path: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def configure_cognee_environment(data_dir: Path | str) -> CogneePaths:
    """Point Cognee at ``data_dir`` and force the security-relevant switches.

    Must run before the first ``import cognee`` in a process.  The file
    encryption key is created once (DPAPI-wrapped on Windows) and exported to
    the process environment only in memory; it never appears in a plaintext
    file.
    """

    base = Path(data_dir).resolve()
    cognee_root = base / "cognee"
    paths = CogneePaths(
        data_root=str(cognee_root / "data"),
        system_root=str(cognee_root / "system"),
        cache_root=str(cognee_root / "cache"),
        logs_root=str(cognee_root / "logs"),
        file_key_path=str(base / "keys" / "cognee-file.key"),
    )
    for directory in (paths.data_root, paths.system_root, paths.cache_root, paths.logs_root):
        Path(directory).mkdir(parents=True, exist_ok=True)

    file_key = load_or_create_key(Path(paths.file_key_path))
    if len(file_key) != KEY_BYTES:
        raise ValueError("Cognee file key must be exactly 32 bytes")

    os.environ.update(
        {
            "DATA_ROOT_DIRECTORY": paths.data_root,
            "SYSTEM_ROOT_DIRECTORY": paths.system_root,
            "CACHE_ROOT_DIRECTORY": paths.cache_root,
            "COGNEE_LOGS_DIR": paths.logs_root,
            "ENABLE_BACKEND_ACCESS_CONTROL": "true",
            "COGNEE_TRACING_ENABLED": "false",
            "ENABLE_TELEMETRY": "false",
            "FILE_ENCRYPTION_ENABLED": "true",
            "FILE_ENCRYPTION_PROVIDER": "local",
            "FILE_ENCRYPTION_KEY": base64.b64encode(file_key).decode("ascii"),
        }
    )
    return paths


def _version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def cognee_config_snapshot(paths: CogneePaths | None = None) -> dict[str, object]:
    """Return the portable (secret-free) configuration snapshot for the release."""

    snapshot: dict[str, object] = {
        "schema": "dushu.cognee-config.v1",
        "cognee_release": _version("cognee") or COGNEE_VERSION,
        "pin": f"cognee=={COGNEE_VERSION}",
        "python": "3.12 (uv-managed private runtime)",
        "security_switches": {
            "ENABLE_BACKEND_ACCESS_CONTROL": "true (forced; never rely on Cognee default)",
            "COGNEE_TRACING_ENABLED": "false",
            "ENABLE_TELEMETRY": "false",
            "DEFAULT_USER_EMAIL": "unset (adapter always passes an explicit Cognee user)",
        },
        "storage_backends": {
            "relational": "sqlite (Cognee default provider)",
            "vector": "lancedb (Cognee default provider)",
            "graph": "ladybug (Cognee default provider)",
        },
        "native_components": {
            package: _version(package)
            for package in (
                "lancedb",
                "pylance",
                "pyarrow",
                "onnxruntime",
                "cryptography",
                "pydantic",
                "sqlalchemy",
                "alembic",
            )
        },
        "embedding_configuration": {
            "provider": "Cognee default (not pinned in P0; no model configured yet)",
            "model": "Cognee default (downloaded local model is Step 04 work)",
            "note": (
                "No embedding or LLM API key is bundled; graph-building pipelines "
                "are not exercised offline in Step 03."
            ),
        },
        "file_encryption": {
            "mechanism": (
                "Cognee application-layer envelope encryption (FILE_ENCRYPTION_ENABLED=true)"
            ),
            "provider": "local",
            "key_custody": (
                "32-byte key in keys/cognee-file.key, DPAPI-wrapped on Windows; "
                "exported to the process environment in memory only"
            ),
            "scope": "objects under Cognee DATA_ROOT_DIRECTORY",
        },
        "metadata_database_encryption": {
            "mechanism": (
                "SQLite metadata DB with application-side AES-256-GCM column encryption "
                "(EncryptedText)"
            ),
            "key_custody": "keys/metadata.key, DPAPI-wrapped on Windows",
            "limitation": (
                "Not full-database page encryption: SQLCipher has no Windows CPython 3.12 "
                "wheel; non-sensitive identifiers remain plaintext columns."
            ),
        },
        "data_layout": paths.to_dict()
        if paths is not None
        else {
            "data_root": "<data_dir>/cognee/data",
            "system_root": "<data_dir>/cognee/system",
            "cache_root": "<data_dir>/cognee/cache",
            "logs_root": "<data_dir>/cognee/logs",
            "file_key_path": "<data_dir>/keys/cognee-file.key",
        },
    }
    return snapshot


def write_config_snapshot(path: Path | str, paths: CogneePaths | None = None) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(cognee_config_snapshot(paths), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    return target
