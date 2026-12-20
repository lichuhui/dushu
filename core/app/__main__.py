"""Entry point used by the desktop shell.

Binds an ephemeral loopback port, prints exactly one JSON handshake line, then serves.
Nothing is printed before the handshake, and a bind failure exits non-zero without
pretending to be ready (ENV-003 / ENV-004).
"""

from __future__ import annotations

import contextlib
import os
import socket
import sys
import threading

import uvicorn

from app.main import VERSION, create_app
from app.runtime import DataDirLock, LaunchConfig, LaunchConfigError, announce_ready


def main() -> int:
    try:
        config = LaunchConfig.from_env()
    except LaunchConfigError as exc:
        print(f"core service refused to start: {exc}", file=sys.stderr, flush=True)
        return 2

    # Fail fast and loudly if another process owns this data directory; do not bind a port
    # the shell could interpret as a healthy service.
    lock = DataDirLock(config.data_dir)
    try:
        lock.acquire()
    except Exception as exc:
        print(f"core service refused to start: {exc}", file=sys.stderr, flush=True)
        return 3
    finally:
        lock.release()

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((config.host, config.port))
    except OSError as exc:
        print(
            f"core service could not bind {config.host}:{config.port}: {exc}",
            file=sys.stderr,
            flush=True,
        )
        return 4
    sock.listen(128)
    port = sock.getsockname()[1]

    announce_ready(sys.stdout, host=config.host, port=port, version=VERSION)

    server = uvicorn.Server(
        uvicorn.Config(
            create_app(config),
            log_level="warning",
            access_log=False,  # access logs would capture request paths; Step 04 owns redaction
            lifespan="on",
        )
    )
    if os.environ.get("DUSHU_EXIT_ON_STDIN_EOF") == "1":
        threading.Thread(target=_shutdown_when_stdin_closes, args=(server,), daemon=True).start()
    try:
        server.run(sockets=[sock])
    finally:
        sock.close()
    return 0


def _shutdown_when_stdin_closes(server: uvicorn.Server) -> None:
    """Parent-death lifeline: the desktop shell holds our stdin pipe open.

    If the shell exits or crashes, the pipe reaches EOF and we shut down instead of lingering
    as an orphan that keeps the data-directory lock. Opt-in via env so terminal and test
    launches are unaffected.
    """

    with contextlib.suppress(Exception):
        while sys.stdin.buffer.read(1):
            continue
    server.should_exit = True


if __name__ == "__main__":
    raise SystemExit(main())
