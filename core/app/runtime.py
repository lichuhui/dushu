"""Runtime contract for the Dushu local core service.

The service is started by the desktop shell as a child process. Two things must hold before
any API call is served:

1. Exactly one process owns a data directory (ENV-003). The lock is taken here, in the
   only process allowed to touch storage, so a shell bug cannot create a second writer.
2. The shell learns the real port from a single JSON handshake line on stdout, because the
   port is ephemeral and must not be a fixed, guessable constant (Design Decision 2).
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

LOCK_FILENAME = ".core.lock"
PID_FILENAME = ".core.pid"
MIN_TOKEN_LENGTH = 32


class LaunchConfigError(RuntimeError):
    """The process was started without a usable launch contract."""


class DataDirInUse(RuntimeError):
    """Another live process already owns this data directory."""


@dataclass(frozen=True)
class LaunchConfig:
    token: str
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 0

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> LaunchConfig:
        env = os.environ if environ is None else environ
        token = env.get("DUSHU_LAUNCH_TOKEN", "")
        if len(token) < MIN_TOKEN_LENGTH:
            raise LaunchConfigError(
                "DUSHU_LAUNCH_TOKEN is missing or shorter than "
                f"{MIN_TOKEN_LENGTH} characters; the core service never starts without a "
                "per-launch credential"
            )
        raw_dir = env.get("DUSHU_DATA_DIR", "")
        if not raw_dir:
            raise LaunchConfigError(
                "DUSHU_DATA_DIR is required; the service has no default data directory"
            )
        data_dir = Path(raw_dir).expanduser().resolve()
        if not data_dir.is_dir():
            raise LaunchConfigError(f"DUSHU_DATA_DIR does not exist: {data_dir}")

        host = env.get("DUSHU_BIND_HOST", "127.0.0.1")
        if host not in {"127.0.0.1", "::1", "localhost"}:
            raise LaunchConfigError(
                f"DUSHU_BIND_HOST={host!r} is not a loopback address; P0 only listens on loopback"
            )

        raw_port = env.get("DUSHU_PORT", "0")
        try:
            port = int(raw_port)
        except ValueError as exc:
            raise LaunchConfigError(f"DUSHU_PORT must be an integer, got {raw_port!r}") from exc
        if not 0 <= port <= 65535:
            raise LaunchConfigError(f"DUSHU_PORT out of range: {port}")

        return cls(token=token, data_dir=data_dir, host=host, port=port)


class DataDirLock:
    """Cross-process exclusive lock on a data directory.

    Uses an OS advisory lock rather than a pid file so a crashed process cannot leave the
    directory permanently locked while a live duplicate process slips through.
    """

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.path = self.data_dir / LOCK_FILENAME
        self.pid_path = self.data_dir / PID_FILENAME
        self._fd: int | None = None

    @property
    def held(self) -> bool:
        return self._fd is not None

    def acquire(self) -> None:
        if self._fd is not None:
            raise RuntimeError("lock is already held by this instance")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            self._lock(fd)
        except OSError as exc:
            holder = self._read_holder()
            os.close(fd)
            raise DataDirInUse(
                f"data directory is already owned by another core service process ({holder}): "
                f"{self.path.parent}"
            ) from exc
        self._fd = fd
        # The pid file is informational only (diagnostics and refusals). The OS lock above is
        # the authority, because a pid file survives crashes and a lock does not.
        with contextlib.suppress(OSError):
            self.pid_path.write_text(f"{os.getpid()}\n", encoding="utf-8")

    def release(self) -> None:
        if self._fd is None:
            return
        try:
            self._unlock(self._fd)
        finally:
            os.close(self._fd)
            self._fd = None
        try:
            if self.pid_path.read_text(encoding="utf-8").strip() == str(os.getpid()):
                self.pid_path.unlink()
        except OSError:
            pass

    def _read_holder(self) -> str:
        try:
            content = self.pid_path.read_text(encoding="utf-8").strip()
        except OSError:
            return "unknown holder"
        return f"pid {content}" if content else "unknown holder"

    @staticmethod
    def _lock(fd: int) -> None:
        if os.name == "nt":
            import msvcrt

            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def _unlock(fd: int) -> None:
        if os.name == "nt":
            import msvcrt

            os.lseek(fd, 0, os.SEEK_SET)
            with contextlib.suppress(OSError):
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_UN)


def announce_ready(
    stream: TextIO,
    *,
    host: str,
    port: int,
    version: str,
    pid: int | None = None,
) -> dict[str, object]:
    """Emit the single handshake line the desktop shell waits for.

    Nothing is printed before this line, so a shell that reads stdout cannot mistake
    startup chatter for readiness.
    """
    if not 0 < port <= 65535:
        raise ValueError(f"cannot announce an unusable port: {port}")
    payload: dict[str, object] = {
        "event": "ready",
        "host": host,
        "port": port,
        "pid": os.getpid() if pid is None else pid,
        "version": version,
        "python": ".".join(str(part) for part in sys.version_info[:3]),
    }
    stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
    stream.flush()
    return payload
