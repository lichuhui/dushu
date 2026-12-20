"""Local model component download state machine (Step 04).

A component is only reported usable after its final file exists, matches the
expected byte size, and its SHA-256 matches the catalog digest.  Partial
downloads stay in a ``.part`` file with a persisted state record so a
cancelled/interrupted download can resume; corrupted or size-mismatched
downloads fail closed and are never marked ready.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

from app.errors import DownloadCancelledError, ModelDownloadError, ValidationError

STATE_FILENAME = "download-state.json"


@dataclass(frozen=True)
class ModelComponent:
    component_id: str
    display_name: str
    role: str
    filename: str
    size_bytes: int
    sha256: str
    source_url: str

    def validate(self) -> None:
        if not self.component_id or "/" in self.component_id or "\\" in self.component_id:
            raise ValidationError("invalid model component id")
        if self.size_bytes <= 0:
            raise ValidationError("model component size must be positive")
        digest = self.sha256.lower()
        if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            raise ValidationError("model component sha256 is invalid")


# Default catalog exposes two small, real public files of the MiniLM embedding runtime.
# The UI shows their byte size and download state; owners can register additional local or
# HTTPS components without rebuilding the application.
DEFAULT_COMPONENTS: tuple[ModelComponent, ...] = (
    ModelComponent(
        component_id="minilm-config",
        display_name="本地语义模型配置",
        role="embedding-config",
        filename="minilm-config.json",
        size_bytes=612,
        sha256="953f9c0d463486b10a6871cc2fd59f223b2c70184f49815e7efbcab5d8908b41",
        source_url="https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/main/config.json",
    ),
    ModelComponent(
        component_id="minilm-tokenizer",
        display_name="本地语义模型分词器",
        role="tokenizer",
        filename="minilm-tokenizer.json",
        size_bytes=466247,
        sha256="be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
        source_url="https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/main/tokenizer.json",
    ),
)

CATALOG_FILENAME = "catalog.json"


def catalog_path(data_dir: Path | str) -> Path:
    return Path(data_dir) / "models" / CATALOG_FILENAME


def load_catalog_components(data_dir: Path | str) -> list[ModelComponent]:
    """Defaults merged with owner-registered components persisted in the data directory."""

    components: dict[str, ModelComponent] = {item.component_id: item for item in DEFAULT_COMPONENTS}
    path = catalog_path(data_dir)
    if not path.exists():
        return list(components.values())
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError("模型组件目录文件损坏, 请修复或删除后重新注册") from exc
    if not isinstance(payload, list):
        raise ValidationError("模型组件目录格式无效")
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        try:
            component = ModelComponent(
                component_id=str(entry["component_id"]),
                display_name=str(entry["display_name"]),
                role=str(entry.get("role") or "model"),
                filename=str(entry["filename"]),
                size_bytes=int(entry["size_bytes"]),
                sha256=str(entry["sha256"]).lower(),
                source_url=str(entry["source_url"]),
            )
            component.validate()
        except (KeyError, TypeError, ValueError, ValidationError):
            continue
        components[component.component_id] = component
    return list(components.values())


def register_catalog_component(data_dir: Path | str, component: ModelComponent) -> ModelComponent:
    component.validate()
    source = urlparse(component.source_url)
    scheme = source.scheme.lower()
    is_windows_path = len(scheme) == 1 and os.name == "nt"
    if scheme not in ("", "file", "http", "https") and not is_windows_path:
        raise ValidationError("模型组件来源只支持本地文件或 HTTP/HTTPS")
    if "/" in component.filename or "\\" in component.filename or component.filename in (".", ".."):
        raise ValidationError("模型组件文件名无效")
    path = catalog_path(data_dir)
    existing: list[dict] = []
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                existing = [item for item in raw if isinstance(item, dict)]
        except (OSError, json.JSONDecodeError):
            existing = []
    existing = [item for item in existing if item.get("component_id") != component.component_id]
    existing.append(asdict(component))
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_json(path, existing)
    return component


def find_catalog_component(data_dir: Path | str, component_id: str) -> ModelComponent | None:
    for item in load_catalog_components(data_dir):
        if item.component_id == component_id:
            return item
    return None


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _state_path(state_dir: Path, component_id: str) -> Path:
    return Path(state_dir) / component_id / STATE_FILENAME


def _atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".state-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, sort_keys=True)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _new_state(component: ModelComponent) -> dict:
    return {
        "component_id": component.component_id,
        "display_name": component.display_name,
        "status": "not_installed",
        "bytes_downloaded": 0,
        "total_bytes": component.size_bytes,
        "sha256": component.sha256.lower(),
        "filename": component.filename,
        "usable": False,
        "error": None,
        "error_category": None,
        "updated_at": _utc_now(),
    }


def load_state(state_dir: Path | str, component_id: str) -> dict:
    path = _state_path(Path(state_dir), component_id)
    if not path.exists():
        return {"component_id": component_id, "status": "not_installed", "usable": False}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return (
            data if isinstance(data, dict) else {"component_id": component_id, "status": "failed"}
        )
    except (OSError, json.JSONDecodeError):
        return {
            "component_id": component_id,
            "status": "failed",
            "usable": False,
            "error": "下载状态文件损坏, 请重新下载该组件. ",
            "error_category": "state_corrupt",
        }


def component_status(
    component: ModelComponent, *, dest_dir: Path | str, state_dir: Path | str
) -> dict:
    """Truthful usable-state detection based on the actual installed file."""

    component.validate()
    final_path = Path(dest_dir) / component.filename
    state = load_state(state_dir, component.component_id)
    status = dict(state)
    usable = False
    if final_path.is_file() and final_path.stat().st_size == component.size_bytes:
        usable = sha256_file(final_path).lower() == component.sha256.lower()
    status["usable"] = usable
    status["installed_path"] = str(final_path) if final_path.exists() else None
    if usable:
        status["status"] = "ready"
        status["bytes_downloaded"] = component.size_bytes
        status["error"] = None
        status["error_category"] = None
    elif status.get("status") == "ready":
        # The state file claimed ready, but the file is missing/corrupt: never trust it.
        status["status"] = "failed"
        status["error"] = "模型文件缺失或校验失败, 请重新下载. "
        status["error_category"] = "integrity_failed"
    return status


def _open_source(component: ModelComponent, offset: int):
    parsed = urlparse(component.source_url)
    scheme = parsed.scheme.lower()
    if scheme in ("",) or (len(scheme) == 1 and os.name == "nt"):
        path = Path(component.source_url)
        if not path.is_file():
            raise ModelDownloadError(
                f"模型来源文件不存在: {path}. 请检查组件目录中的下载地址后重试. "
            )
        handle = path.open("rb")
        handle.seek(offset)
        return handle, component.size_bytes - offset
    if scheme == "file":
        path = Path(unquote(parsed.path))
        if not path.is_file():
            raise ModelDownloadError(f"模型来源文件不存在: {path}. 请检查下载地址后重试. ")
        handle = path.open("rb")
        handle.seek(offset)
        return handle, component.size_bytes - offset
    if scheme in ("http", "https"):
        request = urllib.request.Request(component.source_url)  # noqa: S310
        if offset > 0:
            request.add_header("Range", f"bytes={offset}-")
        try:
            response = urllib.request.urlopen(request, timeout=30)  # noqa: S310
        except Exception as exc:  # urllib raises several error types
            raise ModelDownloadError(
                "模型组件下载失败: 无法连接下载地址. 请检查网络后重试, 已下载进度会保留. "
            ) from exc
        status_code = getattr(response, "status", 200)
        if offset > 0 and status_code != 206:
            response.close()
            # Server ignored Range: restart from zero rather than corrupt the file.
            return _open_source(component, 0)
        return response, component.size_bytes - offset
    raise ModelDownloadError(f"不支持的模型来源协议: {scheme or 'unknown'}")


def download_component(
    component: ModelComponent,
    *,
    dest_dir: Path | str,
    state_dir: Path | str,
    progress_callback: Callable[[int, int], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    chunk_size: int = 64 * 1024,
) -> dict:
    """Download/resume a component, verify integrity, then atomically publish it."""

    component.validate()
    if chunk_size < 1:
        raise ValidationError("chunk_size must be positive")
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    state_path = _state_path(Path(state_dir), component.component_id)
    final_path = dest / component.filename
    part_path = final_path.with_name(final_path.name + ".part")

    current = component_status(component, dest_dir=dest, state_dir=state_dir)
    if current.get("usable"):
        _atomic_json(state_path, current)
        return current

    state = _new_state(component)
    if part_path.exists():
        existing = part_path.stat().st_size
        if 0 < existing < component.size_bytes:
            state["bytes_downloaded"] = existing
    state["status"] = "downloading"
    _atomic_json(state_path, state)

    def finish_cancelled(message: str) -> None:
        state["status"] = "cancelled"
        state["usable"] = False
        state["error"] = message
        state["error_category"] = "cancelled"
        state["updated_at"] = _utc_now()
        _atomic_json(state_path, state)

    try:
        if cancel_check is not None and cancel_check():
            finish_cancelled("下载已取消; 已保留进度, 可稍后继续. ")
            raise DownloadCancelledError("下载已取消; 已保留进度, 可稍后继续. ")
        source, _remaining = _open_source(component, int(state["bytes_downloaded"]))
        try:
            mode = "ab" if state["bytes_downloaded"] > 0 else "wb"
            with part_path.open(mode) as out:
                while True:
                    if cancel_check is not None and cancel_check():
                        finish_cancelled("下载已取消; 已保留进度, 可稍后继续. ")
                        raise DownloadCancelledError("下载已取消; 已保留进度, 可稍后继续. ")
                    chunk = source.read(chunk_size)
                    if not chunk:
                        break
                    if state["bytes_downloaded"] + len(chunk) > component.size_bytes:
                        state["bytes_downloaded"] = component.size_bytes + len(chunk)
                        break
                    out.write(chunk)
                    state["bytes_downloaded"] += len(chunk)
                    state["updated_at"] = _utc_now()
                    _atomic_json(state_path, state)
                    if progress_callback is not None:
                        progress_callback(state["bytes_downloaded"], component.size_bytes)
        finally:
            source.close()
    except DownloadCancelledError:
        finish_cancelled("下载已取消; 已保留进度, 可稍后继续. ")
        raise
    except ModelDownloadError as exc:
        state["status"] = "failed"
        state["error"] = str(exc)
        state["error_category"] = "network"
        state["usable"] = False
        state["updated_at"] = _utc_now()
        _atomic_json(state_path, state)
        raise
    except OSError as exc:
        state["status"] = "failed"
        state["error"] = "写入模型文件失败, 请检查磁盘空间和目录权限后重试. "
        state["error_category"] = "io"
        state["usable"] = False
        state["updated_at"] = _utc_now()
        _atomic_json(state_path, state)
        raise ModelDownloadError(state["error"]) from exc

    if state["bytes_downloaded"] != component.size_bytes:
        state["status"] = "failed"
        state["error"] = (
            f"模型组件大小不符: 期望 {component.size_bytes} 字节, "
            f"实际 {state['bytes_downloaded']} 字节. 已保留进度, 可重试. "
        )
        state["error_category"] = "size_mismatch"
        state["usable"] = False
        state["updated_at"] = _utc_now()
        _atomic_json(state_path, state)
        raise ModelDownloadError(state["error"])

    actual_digest = sha256_file(part_path)
    if actual_digest.lower() != component.sha256.lower():
        # Integrity mismatch means the partial data cannot be trusted; remove it.
        part_path.unlink(missing_ok=True)
        state.update(
            {
                "status": "failed",
                "bytes_downloaded": 0,
                "usable": False,
                "error": "模型组件 SHA-256 校验失败, 已丢弃下载内容, 请重新下载. ",
                "error_category": "integrity_failed",
                "updated_at": _utc_now(),
            }
        )
        _atomic_json(state_path, state)
        raise ModelDownloadError(state["error"])

    os.replace(part_path, final_path)
    state.update(
        {
            "status": "ready",
            "usable": True,
            "bytes_downloaded": component.size_bytes,
            "error": None,
            "error_category": None,
            "updated_at": _utc_now(),
        }
    )
    _atomic_json(state_path, state)
    return state


def component_descriptor(
    component: ModelComponent, *, dest_dir: Path | str, state_dir: Path | str
) -> dict:
    """Catalog metadata + truthful current state for UI/API display."""

    component.validate()
    status = component_status(component, dest_dir=dest_dir, state_dir=state_dir)
    return {
        **asdict(component),
        "state": status,
    }
