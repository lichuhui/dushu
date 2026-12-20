"""Opt-in LAN HTTPS adapter (default disabled) with paired-device authentication (Step 08).

The adapter exposes only a tiny allowlisted surface: a health/presence endpoint and an
identity endpoint gated by a paired device credential. It never forwards Cognee management
routes or the loopback FastAPI management API.
"""

from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import ssl
import threading
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from app.collaboration import DeviceService
from app.errors import DushuError, HostOfflineError, LanDisabledError, ValidationError
from app.permissions import PermissionService
from app.storage import MetadataStore

DEFAULT_BIND_HOST = "127.0.0.1"
DEFAULT_PORT = 8443
SERVICE_NAME = "dushu-lan"
LAN_ALLOWED_PATHS = ("/lan/health", "/lan/me")


@dataclass(frozen=True)
class LanSettings:
    enabled: bool = False
    bind_host: str = DEFAULT_BIND_HOST
    port: int = DEFAULT_PORT

    def public_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["default_enabled"] = False
        payload["state"] = "enabled" if self.enabled else "disabled"
        return payload


class LanSettingsStore:
    """Persist owner's explicit LAN toggle; defaults to disabled when absent."""

    def __init__(self, data_dir: Path | str) -> None:
        self.path = Path(data_dir) / "lan_settings.json"

    def load(self) -> LanSettings:
        if not self.path.is_file():
            return LanSettings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return LanSettings()
        if not isinstance(raw, dict):
            return LanSettings()
        enabled = bool(raw.get("enabled", False))
        host = str(raw.get("bind_host") or DEFAULT_BIND_HOST).strip()
        port = raw.get("port", DEFAULT_PORT)
        if not host or not isinstance(port, int) or not (1024 <= port <= 65535):
            return LanSettings()
        return LanSettings(enabled=enabled, bind_host=host, port=port)

    def save(self, settings: LanSettings) -> LanSettings:
        if not isinstance(settings.enabled, bool):
            raise ValidationError("enabled must be a boolean")
        host = settings.bind_host.strip()
        if not host or any(ch.isspace() for ch in host):
            raise ValidationError("bind_host is invalid")
        if not isinstance(settings.port, int) or not (1024 <= settings.port <= 65535):
            raise ValidationError("port must be between 1024 and 65535")
        clean = LanSettings(enabled=settings.enabled, bind_host=host, port=settings.port)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(asdict(clean), indent=2), encoding="utf-8")
        with contextlib.suppress(OSError):
            os.chmod(tmp, 0o600)
        tmp.replace(self.path)
        return clean


def _ensure_self_signed_cert(cert_dir: Path, bind_host: str) -> tuple[Path, Path]:
    cert_dir.mkdir(parents=True, exist_ok=True)
    cert_path = cert_dir / "cert.pem"
    key_path = cert_dir / "key.pem"
    if cert_path.is_file() and key_path.is_file():
        return cert_path, key_path
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Dushu Local Host")])
    now = datetime.now(UTC)
    san: list[x509.GeneralName] = [
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
    ]
    try:
        parsed = ipaddress.ip_address(bind_host)
        san.append(x509.IPAddress(parsed))
    except ValueError:
        pass
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    with contextlib.suppress(OSError):
        os.chmod(key_path, 0o600)
    return cert_path, key_path


class _LanHandler(BaseHTTPRequestHandler):
    server_version = "DushuLan/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/lan/health":
            self._send_json(
                200,
                {"service": SERVICE_NAME, "host_online": True, "adapter": "https-allowlist"},
            )
            return
        if path == "/lan/me":
            token = self.headers.get("X-Dushu-Device", "")
            service: DeviceService = self.server.device_service  # type: ignore[attr-defined]
            permissions: PermissionService = self.server.permissions  # type: ignore[attr-defined]
            try:
                identity = service.resolve_device_token(token)
            except DushuError:
                self._send_json(401, {"error": "invalid_device"})
                return
            try:
                datasets = permissions.list_authorized_datasets(identity.user_id, "read")
            except DushuError:
                self._send_json(401, {"error": "invalid_device"})
                return
            self._send_json(
                200,
                {
                    "service": SERVICE_NAME,
                    "user": {
                        "id": identity.user_id,
                        "display_name": identity.display_name,
                        "is_owner": identity.is_owner,
                        "permission_version": identity.permission_version,
                    },
                    "device": {
                        "id": identity.device_id,
                        "name": identity.device_name,
                    },
                    "datasets": [
                        {
                            "id": item.id,
                            "display_name": item.display_name,
                            "project_id": item.project_id,
                        }
                        for item in datasets
                    ],
                    "management_exposed": False,
                },
            )
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        self._send_json(404, {"error": "not_found"})

    def do_PUT(self) -> None:
        self._send_json(404, {"error": "not_found"})

    def do_DELETE(self) -> None:
        self._send_json(404, {"error": "not_found"})


class _LanHttpServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class LanServer:
    """Explicitly started LAN HTTPS server; refuses to start while disabled."""

    def __init__(
        self,
        settings: LanSettings,
        store: MetadataStore,
        *,
        cert_dir: Path | str | None = None,
        permissions: PermissionService | None = None,
        device_service: DeviceService | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.permissions = permissions or PermissionService(store)
        self.device_service = device_service or DeviceService(store)
        self.cert_dir = (
            Path(cert_dir) if cert_dir is not None else store.data_dir / "lan_certs"  # type: ignore[attr-defined]
        )
        self._httpd: _LanHttpServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int | None = None

    @property
    def running(self) -> bool:
        return self._httpd is not None

    @property
    def base_url(self) -> str:
        if self._httpd is None or self.port is None:
            raise HostOfflineError("LAN adapter is not running")
        host = self.settings.bind_host
        if host in {"0.0.0.0", "::"}:  # noqa: S104 - owner explicitly opts into LAN binding
            host = "127.0.0.1"
        return f"https://{host}:{self.port}"

    def start(self) -> LanServer:
        if not self.settings.enabled:
            raise LanDisabledError("LAN collaboration is disabled by default; owner must enable it")
        if self._httpd is not None:
            return self
        cert_path, key_path = _ensure_self_signed_cert(self.cert_dir, self.settings.bind_host)
        httpd = _LanHttpServer((self.settings.bind_host, self.settings.port), _LanHandler)
        httpd.device_service = self.device_service  # type: ignore[attr-defined]
        httpd.permissions = self.permissions  # type: ignore[attr-defined]
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
        httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
        self._httpd = httpd
        self.port = int(httpd.server_address[1])
        self._thread = threading.Thread(target=httpd.serve_forever, daemon=True, name="dushu-lan")
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._httpd is None:
            return
        self._httpd.shutdown()
        self._httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._httpd = None
        self._thread = None

    def __enter__(self) -> LanServer:
        return self.start()

    def __exit__(self, *_: object) -> None:
        self.stop()


def _ssl_unverified_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


def probe_lan_host(base_url: str, timeout: float = 1.5) -> dict[str, Any]:
    """Probe the authoritative host; never reports available when unreachable."""

    url = base_url.rstrip("/") + "/lan/health"
    try:
        with urllib.request.urlopen(  # noqa: S310 - fixed local health URL
            url, timeout=timeout, context=_ssl_unverified_context()
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return {
            "available": False,
            "state": "host_offline",
            "host_online": False,
            "error_kind": f"http_{exc.code}",
            "message": "无法确认主机在线\uff0c请稍后重试",
        }
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return {
            "available": False,
            "state": "host_offline",
            "host_online": False,
            "error_kind": type(exc).__name__,
            "message": "主机离线\uff0c当前无法访问协作服务\uff0c操作未完成",
        }
    healthy = payload.get("service") == SERVICE_NAME and payload.get("host_online") is True
    if not healthy:
        return {
            "available": False,
            "state": "host_offline",
            "host_online": False,
            "error_kind": "invalid_health_payload",
            "message": "主机响应不符合预期\uff0c连接不可用",
        }
    return {
        "available": True,
        "state": "host_online",
        "host_online": True,
        "service": SERVICE_NAME,
    }


class LanClient:
    """Remote client helper with explicit unavailable states (no fake success)."""

    def __init__(self, base_url: str, *, timeout: float = 1.5) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def probe(self) -> dict[str, Any]:
        return probe_lan_host(self.base_url, timeout=self.timeout)

    def require_online(self) -> dict[str, Any]:
        status = self.probe()
        if not status.get("available"):
            raise HostOfflineError("主机离线\uff0c当前无法访问协作服务")
        return status

    def me(self, device_token: str) -> dict[str, Any]:
        status = self.probe()
        if not status.get("available"):
            return {
                "available": False,
                "state": "host_offline",
                "message": "主机离线\uff0c当前无法访问协作服务",
            }
        request = urllib.request.Request(  # noqa: S310 - local fixed LAN URL
            self.base_url + "/lan/me",
            headers={"X-Dushu-Device": device_token},
            method="GET",
        )
        try:
            with urllib.request.urlopen(  # noqa: S310 - fixed local allowlisted path
                request, timeout=self.timeout, context=_ssl_unverified_context()
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                return {
                    "available": True,
                    "state": "device_rejected",
                    "message": "设备配对凭证已失效\uff0c需要重新配对",
                }
            return {
                "available": False,
                "state": "host_offline",
                "error_kind": f"http_{exc.code}",
                "message": "主机响应异常\uff0c操作未完成",
            }
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {
                "available": False,
                "state": "host_offline",
                "error_kind": type(exc).__name__,
                "message": "主机离线\uff0c当前无法访问协作服务\uff0c操作未完成",
            }
        return {"available": True, "state": "online", **payload}

    def post_json(self, path: str, payload: dict[str, Any], *, device_token: str) -> dict[str, Any]:
        if path not in LAN_ALLOWED_PATHS:
            raise ValidationError("path is not exposed by the LAN adapter")
        status = self.probe()
        if not status.get("available"):
            return {
                "available": False,
                "state": "host_offline",
                "message": "主机离线\uff0c操作未完成",
            }
        request = urllib.request.Request(  # noqa: S310 - local allowlisted URL
            self.base_url + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Dushu-Device": device_token},
            method="POST",
        )
        try:
            with urllib.request.urlopen(  # noqa: S310 - fixed local allowlisted path
                request, timeout=self.timeout, context=_ssl_unverified_context()
            ) as response:
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {
                "available": False,
                "state": "host_offline",
                "error_kind": type(exc).__name__,
                "message": "主机离线\uff0c操作未完成",
            }


__all__ = [
    "DEFAULT_BIND_HOST",
    "DEFAULT_PORT",
    "LAN_ALLOWED_PATHS",
    "LanClient",
    "LanServer",
    "LanSettings",
    "LanSettingsStore",
    "probe_lan_host",
]
